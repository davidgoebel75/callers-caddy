"""SqView-Datenbank-Reader fuer Callers Caddy Migration.

Liest Daten aus sqview.db (Benutzer-Daten) und optional utility.db (Referenzdaten).
SqView speichert Texte teilweise in CP1252-Encoding.
"""

import os
import re
import sqlite3

import song_catalog
import song_match
from migration.converter import Converter
from zip_import import AUDIO_EXTENSIONS

_known_labels_cache = None


def known_labels() -> frozenset:
    """Labelnamen und -kuerzel aus dem Song-Katalog (einmal geladen). Leer, wenn
    kein Katalog da ist — dann greifen nur die generischen Muster."""
    global _known_labels_cache
    if _known_labels_cache is None:
        cat = song_catalog.get_catalog()
        _known_labels_cache = cat.label_names() if cat else frozenset()
    return _known_labels_cache


def parse_sqview_name(stem: str) -> song_match.ParsedName:
    """Titel/Label/Nummer eines SqView-Dateinamens (mit Katalog-Labels)."""
    return song_match.parse_name(stem, known_labels=known_labels())


# Ziffer vor dem Titel (intern#307, Entscheidung David 15.12.2026):
# - einzelne 0/1/2 + Leerzeichen ('1 Glory Days', '0 Avicii - Hey Brother'):
#   Kennzeichen des Nutzers -> aus dem Titel, als Genre 'SqView <Ziffer>'
# - CD-Tracknummer mit fuehrender Null ('02 Conquest of Paradise'): weg,
#   auch ohne Leerzeichen vor einem Buchstaben ('00Yakety Yak')
# Echte Titel mit Zahl ('8 Days A Week', '9 to 5', '10 Meter geh') bleiben.
_TITLE_MARK = re.compile(r"^([0-2])\s+(?=\S)")
_TITLE_TRACK = re.compile(r"^0\d(?:\s+(?=\S)|(?=[^\W\d_]))")
PREFIX_GENRE = "SqView {mark}"


def split_title_prefix(title: str) -> tuple:
    """(Titel ohne Vorsatz, Kennziffer oder '')."""
    m = _TITLE_MARK.match(title or "")
    if m:
        return title[m.end():], m.group(1)
    m = _TITLE_TRACK.match(title or "")
    if m:
        return title[m.end():], ""
    return title, ""


class SqViewReader:
    """Liest Song-Einstellungen, Abspielhistorie und Lyrics-Zuordnungen aus SqView."""

    # SqView kodiert den Apostroph (') literal als die drei Zeichen [¤]
    # (Byte 0xA4 = ¤ in CP1252, eingerahmt von eckigen Klammern).
    APOSTROPHE_ESCAPE = "[¤]"

    @staticmethod
    def clean_text(s: str) -> str:
        """Wandelt SqView-Escapes in lesbare Zeichen (Apostroph) um."""
        if not s:
            return s
        return s.replace(SqViewReader.APOSTROPHE_ESCAPE, "'")

    # Spalten der music-Tabelle, die der Reader nutzt. Nicht jede SqView-
    # Version hat alle (z. B. fehlt pitchfloat in aelteren DBs, intern#307 B1).
    MUSIC_COLUMNS = ("path", "speed", "pitch", "tempo", "volume", "loopset",
                     "loopstop", "markers", "rate", "comment", "date",
                     "length", "keypitch", "keytime", "pitchfloat")

    @staticmethod
    def path_key(path: str) -> str:
        """Vergleichsschluessel fuer SqView-Pfade: Trenner vereinheitlicht,
        Gross-/Kleinschreibung egal (SqView schreibt C:\\SqView und
        C:\\sqview gemischt, intern#307 S4)."""
        return str(path or "").strip().replace("/", "\\").lower()

    @staticmethod
    def is_supported_audio(filename: str) -> bool:
        """True fuer Formate, die Callers Caddy abspielen kann."""
        return filename.lower().endswith(AUDIO_EXTENSIONS)

    def __init__(self, sqview_db_path: str):
        self._db_path = sqview_db_path
        self._base_dir = os.path.dirname(sqview_db_path)
        self._conn = sqlite3.connect(sqview_db_path)
        self._conn.text_factory = lambda b: b.decode('cp1252', errors='replace')
        # Von read_all_song_paths() uebersprungene Dateien in Formaten, die CC
        # nicht abspielt (WMA, MID ...): Liste der Original-Pfade.
        self.unsupported_paths: list[str] = []

    def _table_columns(self, table: str) -> set[str]:
        cur = self._conn.cursor()
        cur.execute(f'PRAGMA table_info("{table}")')
        return {row[1].lower() for row in cur.fetchall()}

    def get_summary(self) -> dict:
        """Gibt eine Uebersicht der verfuegbaren Daten zurueck."""
        all_songs = self.read_all_song_paths()
        cur = self._conn.cursor()
        # Lokationen = distinct track.name, aber "track music" (Default) zaehlt
        # als eine, da CaRo nie Tanznamen eingegeben hat
        cur.execute("SELECT COUNT(DISTINCT name) FROM track WHERE name IS NOT NULL AND name != ''")
        locations = cur.fetchone()[0]
        cur.execute("SELECT COUNT(*) FROM track")
        history = cur.fetchone()[0]
        cur.execute("SELECT COUNT(*) FROM cuesheet")
        lyrics = cur.fetchone()[0]
        return {
            "songs": len(all_songs),
            "locations": locations,
            "history": history,
            "lyrics": lyrics,
        }

    def read_songs(self) -> list[dict]:
        """Liest alle Eintraege der music-Tabelle (Song-Einstellungen).

        Jeder Dict hat alle Schluessel aus MUSIC_COLUMNS; Spalten, die es in
        dieser SqView-Version nicht gibt, sind None.
        """
        present = self._table_columns("music")
        cols = [c for c in self.MUSIC_COLUMNS if c in present]
        cur = self._conn.cursor()
        cur.execute(
            f"SELECT {', '.join(cols)} FROM music WHERE path != 'dummydb'")
        rows = []
        for row in cur.fetchall():
            d = dict.fromkeys(self.MUSIC_COLUMNS)
            d.update(zip(cols, row))
            rows.append(d)
        return rows

    def read_all_song_paths(self) -> list[dict]:
        """Liest ALLE Songs der Quelle: music-Tabelle (volle Bibliothek inkl.
        Loop/Pitch) plus zusaetzliche Songs aus markext1/2/3 und track.fullpath.

        Die music-Tabelle ist die eigentliche Song-Bibliothek (kann mehrere
        tausend Eintraege haben). markext (aktuelle Listen) und track
        (Abspielhistorie) liefern ergaenzend Songs, die (noch) keinen
        music-Eintrag haben.

        Die Klassifizierung (is_pattern/is_singing) ist hier nur vorlaeufig
        anhand des Pfades (path_is_*). Die endgueltige Einstufung erfolgt im
        Worker, sobald Loop- und Lyrics-Informationen bekannt sind.

        Schluessel ist der volle Pfad (path_key), nicht der Dateiname:
        gleichnamige Dateien in verschiedenen Ordnern bleiben getrennte Songs
        (intern#307 S1). Formate, die CC nicht abspielt, landen in
        self.unsupported_paths statt still zu verschwinden (S2).
        """
        cur = self._conn.cursor()
        songs = {}  # {path_key: dict}
        self.unsupported_paths = []
        unsupported_keys = set()

        def accept(path: str) -> bool:
            """Prueft Format und Dublette; merkt sich nicht abspielbare."""
            key = self.path_key(path)
            if not key or key == 'dummydb' or key in songs:
                return False
            if not self.is_supported_audio(path):
                if key not in unsupported_keys:
                    unsupported_keys.add(key)
                    self.unsupported_paths.append(path)
                return False
            return True

        # 1. music-Tabelle = vollstaendige Song-Bibliothek (mit Loop/Pitch)
        # Derselbe Pfad kann mehrfach in music stehen (andere Schreibweise).
        # Dann ergaenzen sich die Eintraege: leere Felder des ersten werden
        # aus dem spaeteren gefuellt (sonst gingen Bewertungen verloren).
        for raw in self.read_songs():
            p = str(raw.get('path', '') or '')
            key = self.path_key(p)
            if key in songs:
                self._merge_settings(songs[key], self._settings_from(raw))
                continue
            if not accept(p):
                continue
            d = self._make_song_dict(os.path.basename(p), p)
            d.update(self._settings_from(raw))
            songs[key] = d

        # 2. markext-Tabellen (aktuelle Listen) und 3. track.fullpath
        #    (Abspielhistorie) — Songs ohne music-Eintrag
        queries = [f'SELECT path FROM "{t}"'
                   for t in ('markext1', 'markext2', 'markext3')]
        queries.append("SELECT fullpath FROM track "
                       "WHERE fullpath IS NOT NULL AND fullpath != ''")
        for sql in queries:
            try:
                cur.execute(sql)
            except sqlite3.Error:
                continue
            for (path,) in cur.fetchall():
                path = str(path or '')
                if accept(path):
                    songs[self.path_key(path)] = self._make_song_dict(
                        os.path.basename(path.replace('/', '\\')), path)

        return list(songs.values())

    # Default-Werte der Song-Einstellungen; gilt beim Zusammenfuehren als leer
    _SETTING_DEFAULTS = {'loop_in': 0.0, 'loop_out': 0.0, 'pitch': 0,
                         'comment': '', 'quality': 0, 'volume': 1.0,
                         'tempo': 1.0, 'markers': ()}

    # Uebliche Abtastraten. SqView-'speed' ist sonst die Abtastrate der Datei;
    # ein anderer Wert ist eine Geschwindigkeitsaenderung, die CC nicht
    # uebernimmt (Entscheidung David 17.12.2026: nur warnen).
    STANDARD_SAMPLE_RATES = frozenset((8000, 11025, 12000, 16000, 22050, 24000,
                                       32000, 44100, 48000, 88200, 96000))

    @staticmethod
    def parse_markers(text) -> tuple:
        """SqView-Marker '01:00;01:22;' -> (60.0, 82.0) (intern#307 F3).

        Sortiert, ohne Dubletten und ohne 0-Zeiten."""
        times = set()
        for m in re.finditer(r"(\d+):(\d{1,2}(?:[.,]\d+)?)", str(text or "")):
            t = int(m.group(1)) * 60 + float(m.group(2).replace(",", "."))
            if t > 0:
                times.add(round(t, 3))
        return tuple(sorted(times))

    @staticmethod
    def odd_speed(raw: dict) -> int:
        """SqView-'speed', wenn er keine uebliche Abtastrate ist, sonst 0."""
        try:
            speed = int(float(raw.get('speed') or 0))
        except (ValueError, TypeError):
            return 0
        if speed <= 0 or speed in SqViewReader.STANDARD_SAMPLE_RATES:
            return 0
        return speed

    @staticmethod
    def _settings_from(raw: dict) -> dict:
        """Song-Einstellungen aus einer music-Zeile."""
        return {
            'loop_in': float(raw.get('loopset', 0) or 0),
            'loop_out': float(raw.get('loopstop', 0) or 0),
            'pitch': int(raw.get('pitch', 0) or 0),
            'comment': str(raw.get('comment', '') or '').strip(),
            # W2: SqView-Bewertung 0-9 passt 1:1 auf CC quality 0-9
            'quality': min(9, max(0, int(raw.get('rate') or 0))),
            # W3: Lautstaerke 0-100 -> Faktor 0.0-1.0 (leer = 100)
            'volume': Converter.convert_volume(raw.get('volume')),
            # W1: Tempo in % Aenderung -> Faktor (-3 -> 0.97)
            'tempo': Converter.convert_tempo_percent(raw.get('tempo')),
            # F3: Marker -> CC-Sprungmarken
            'markers': SqViewReader.parse_markers(raw.get('markers')),
            # speed wird nicht uebernommen, nur gemeldet
            'odd_speed': SqViewReader.odd_speed(raw),
        }

    @classmethod
    def _merge_settings(cls, target: dict, extra: dict):
        """Fuellt leere Felder in target aus extra (Dubletten in music).
        Loop-Punkte nur als Paar, nie halb aus zwei Zeilen."""
        if not (target['loop_in'] or target['loop_out']):
            target['loop_in'] = extra['loop_in']
            target['loop_out'] = extra['loop_out']
        for k in ('pitch', 'comment', 'quality', 'volume', 'tempo',
                  'markers', 'odd_speed'):
            default = cls._SETTING_DEFAULTS.get(k, 0)
            if target.get(k, default) == default:
                target[k] = extra.get(k, default)

    def _make_song_dict(self, filename: str, fullpath: str) -> dict:
        """Erstellt ein Song-Basis-Dict aus Dateiname und vollstaendigem Pfad.

        Der Pfad liefert nur Indizien (path_is_singing/path_is_patter) — die
        endgueltige P/S/PS-Einstufung trifft der Worker anhand von Loops und
        Lyrics. is_pattern/is_singing bleiben hier vorlaeufig 0.
        """
        # W7 (intern#307): Titel/Label/Nummer ueber die gemeinsame Match-Basis
        # trennen ("SIR 0350 - Georgy Girl" -> "Georgy Girl" / "SIR 0350").
        # stem = ganzer bereinigter Name, weiter fuer die Lyrics-Heuristik.
        stem = SqViewReader.clean_text(os.path.splitext(filename)[0]).strip()
        parsed = parse_sqview_name(stem)
        title, title_mark = split_title_prefix(parsed.title or stem)
        # intern#307: Label vermutet, aber nicht erkannt -> To-do-Marker
        label_check = (not parsed.label_name and not parsed.number
                       and song_match.label_suspected(stem))
        path_lower = fullpath.lower()
        path_is_singing = any(
            k in path_lower for k in ('singer', 'vocal', 'karaoke', 'singing')
        )
        path_is_patter = any(
            k in path_lower for k in ('patter', 'hoedown')
        )
        return {
            'filename': filename,        # roh (fuer Datei-Matching auf Platte)
            'fullpath': fullpath,
            'title': title,              # bereinigt, ohne Label
            'stem': stem,                # ganzer bereinigter Dateiname
            'label': parsed.label_full,  # z. B. "SIR 0350"
            'label_name': parsed.label_name,
            'number': parsed.number,
            'label_check': label_check,
            'title_mark': title_mark,    # Kennziffer 0/1/2 oder ''
            'path_is_singing': 1 if path_is_singing else 0,
            'path_is_patter': 1 if path_is_patter else 0,
            'is_pattern': 0,             # vorlaeufig — Worker finalisiert
            'is_singing': 0,
            'loop_in': 0.0,
            'loop_out': 0.0,
            'pitch': 0,
            'comment': '',
            'quality': 0,
            'volume': 1.0,
            'tempo': 1.0,
            'markers': (),
            'odd_speed': 0,
        }

    @staticmethod
    def match_lyrics(title: str, lyrics_map: dict) -> str:
        """Sucht eine passende Lyrics-Datei fuer einen Song-Titel.

        lyrics_map: {dateiname_ohne_ext_lower: original_dateiname}

        Strategien (in Reihenfolge):
        1. Exakter Match (title_lower == key)
        2. Label am Ende abschneiden: "Song - LABEL 123" → "Song"
        3. Normalisiert (nur Alphanumerisch, case-insensitiv)
        4. Normalisiert + ohne Label
        """
        def norm(s: str) -> str:
            return re.sub(r'[^a-z0-9]', '', s.lower())

        title_lower = title.lower().strip()

        # 1. Exakter Match
        if title_lower in lyrics_map:
            return lyrics_map[title_lower]

        # 2. Label vom Ende abschneiden: letztes " - ..." entfernen
        short = title
        if ' - ' in title:
            short = title.rsplit(' - ', 1)[0].strip()
            short_lower = short.lower()
            if short_lower in lyrics_map:
                return lyrics_map[short_lower]

        # 3. Normalisiert
        title_norm = norm(title_lower)
        for key, fname in lyrics_map.items():
            if norm(key) == title_norm:
                return fname

        # 4. Normalisiert + ohne Label
        if short != title:
            short_norm = norm(short.lower())
            for key, fname in lyrics_map.items():
                if norm(key) == short_norm:
                    return fname

        return ""

    def read_marriages(self) -> dict:
        """Liest Song-Lyrics-Zuordnungen (marry-Tabelle).

        Returns: {mp3_fullpath_lower: lyrics_fullpath}
        """
        cur = self._conn.cursor()
        cur.execute("SELECT path, html FROM marry")
        result = {}
        for mp3_path, html_path in cur.fetchall():
            if mp3_path and html_path:
                result[self.path_key(mp3_path)] = html_path
        return result

    def read_track(self) -> list[dict]:
        """Liest die Abspielhistorie (track-Tabelle).

        Jeder Dict hat: date, time, path (Dateiname), name (Dance/Event),
        list (Listennummer 1-3), fullpath, level
        """
        cur = self._conn.cursor()
        cur.execute("SELECT date, time, path, name, list, fullpath, level FROM track")
        cols = [d[0] for d in cur.description]
        return [dict(zip(cols, row)) for row in cur.fetchall()]

    def read_ini(self, prefix: str = None) -> dict:
        """Liest INI-Einstellungen. Optional gefiltert nach Prefix.

        Returns: {name: value}
        """
        cur = self._conn.cursor()
        if prefix:
            cur.execute("SELECT name, value FROM ini WHERE name LIKE ?",
                        (f"{prefix}%",))
        else:
            cur.execute("SELECT name, value FROM ini")
        return {row[0]: row[1] for row in cur.fetchall()}

    def read_marks(self) -> dict[int, list[str]]:
        """Markierte Songs der SqView-Listen 1-3 (markext1..3): {Nummer: [Pfade]}."""
        cur = self._conn.cursor()
        marks = {}
        for n in (1, 2, 3):
            try:
                cur.execute(f'SELECT path FROM "markext{n}"')
            except sqlite3.Error:
                continue
            paths = [str(p or "") for (p,) in cur.fetchall()]
            paths = [p for p in paths if p.strip()]
            if paths:
                marks[n] = paths
        return marks

    def get_music_dirs(self) -> list[str]:
        """Liest die konfigurierten Musik-Verzeichnisse aus der INI."""
        ini = self.read_ini("music - dirpath")
        dirs = []
        seen = set()
        for key in sorted(ini.keys()):
            val = ini[key].strip()
            if val and val.lower() not in seen:
                seen.add(val.lower())
                dirs.append(val)
        return dirs

    def get_lyrics_dir(self) -> str:
        """Liest das konfigurierte Lyrics-Verzeichnis aus der INI."""
        ini = self.read_ini("lyrics - pathglobal")
        return ini.get("lyrics - pathglobal", "").strip()

    def close(self):
        if self._conn:
            self._conn.close()
            self._conn = None
