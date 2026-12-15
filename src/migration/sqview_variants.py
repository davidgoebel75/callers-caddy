"""SqView-Migration: alle Audiodateien der Musikordner und Varianten (intern#307 S3).

- S3/F5: Neben den Songs mit SqView-Eintrag koennen alle uebrigen Audiodateien
  der SqView-Musikordner als Songs angelegt werden. Der Umfang ist eine
  Nutzerentscheidung (AudioScope).
- F6: Durchsucht werden nur die in SqView konfigurierten Musikordner
  (INI `music - dirpath1..3`), auf den gewaehlten Musik-Ordner umgebogen.
- Varianten: Dateien desselben Songs im selben Ordner (gleiches Label+Nummer
  und gleicher Titel, z. B. "(High Key)", "(ohne Harmony)", "(NL)") werden zu
  einer Gruppe. Eine Hauptdatei wird der Song, die anderen werden
  Musik-Varianten (song_properties music_N_*). Welche Datei die Hauptdatei ist,
  schlaegt group_variants() vor; der Nutzer kann es im Dialog aendern.

GUI-frei und ohne Qt, damit eigenstaendig testbar.
"""

from __future__ import annotations

import os
import re
from dataclasses import dataclass, field

import song_match
import zip_import
from migration.sqview_file_match import AudioFileIndex, file_stem, label_key
from migration.sqview_reader import SqViewReader


class AudioScope:
    """Welche Audiodateien die Migration als Songs anlegt (S3/F5)."""
    ALL = "all"        # alle Dateien der SqView-Musikordner
    LISTED = "listed"  # nur Songs mit SqView-Eintrag (bisheriges Verhalten)
    DEFAULT = ALL


# Status einer Variantengruppe
CLEAR = "clear"      # genau eine Datei ohne Zusatz -> Hauptdatei eindeutig
ENTRY = "entry"      # nur eine Datei hat einen SqView-Eintrag -> Vorschlag
OPEN = "open"        # keine eindeutige Hauptdatei -> Vorschlag: getrennt lassen


def best_match(candidates: list, sqview_fullpath: str) -> str:
    """Waehlt bei mehreren gleichnamigen Dateien die mit dem laengsten
    gemeinsamen Pfad-Suffix zum alten SqView-Pfad (sonst die erste).

    So landen zwei gleichnamige SqView-Songs (unterschiedliche Quellpfade)
    auf unterschiedlichen Zieldateien statt zu kollidieren.
    """
    if not candidates:
        return ""
    if len(candidates) == 1:
        return candidates[0]
    sv = [p for p in os.path.normpath(sqview_fullpath).lower().split(os.sep) if p]
    best, best_score = candidates[0], -1
    for c in candidates:
        cp = [p for p in os.path.normpath(c).lower().split(os.sep) if p]
        score = 0
        for a, b in zip(reversed(sv), reversed(cp)):
            if a == b:
                score += 1
            else:
                break
        if score > best_score:
            best, best_score = c, score
    return best


def assign_audio(songs: list, index: AudioFileIndex):
    """Ordnet jedem SqView-Song seine Audiodatei zu (raw['_src'], raw['_how']).

    Erst die direkten Treffer (exakter Dateiname) fuer ALLE Songs, damit die
    unscharfe Suche keine schon vergebene Datei nimmt; danach die unscharfe
    Suche (S5). '_how' ist '' bei direktem Treffer, sonst der Suchweg.
    """
    for raw in songs:
        cands = index.direct_candidates(raw['filename'])
        raw['_src'] = best_match(cands, raw.get('fullpath', '')) if cands else ""
        raw['_how'] = ""
        index.claim(raw['_src'])
    for raw in songs:
        if not raw['_src']:
            raw['_src'], raw['_how'] = index.find_fuzzy(raw['filename'])
    _resolve_shared_files(songs, index)


def _parent_dir(path: str) -> str:
    """Name des Ordners, in dem die Datei liegt (klein, ohne Pfad)."""
    parts = _path_parts(path)
    return parts[-2].lower() if len(parts) >= 2 else ""


def _resolve_shared_files(songs: list, index: AudioFileIndex):
    """Mehrere Songs auf derselben Datei: wer aus einem anderen Ordner kommt,
    bekommt per unscharfer Suche eine freie Datei aus seinem Ordner
    (intern#307: 'GrandMarch\\13 - X' liegt jetzt als 'GrandMarch\\03 - X' vor,
    der direkte Treffer war 'Pattern\\13 - X').

    Findet die Suche nichts, bleibt die gemeinsame Datei; die Songs werden
    dann von merge_same_file() zusammengefuehrt.
    """
    by_src: dict[str, list] = {}
    for raw in songs:
        if raw.get('_src'):
            by_src.setdefault(os.path.normcase(raw['_src']), []).append(raw)
    for src_key, group in by_src.items():
        if len(group) < 2:
            continue
        file_dir = _parent_dir(src_key)
        for raw in group:
            want_dir = _parent_dir(raw.get('fullpath', ''))
            if not want_dir or want_dir == file_dir:
                continue
            path, how = index.find_fuzzy(raw['filename'], only_dir=want_dir)
            if path:
                raw['_src'], raw['_how'] = path, how


def merge_same_file(songs: list):
    """Fuehrt SqView-Songs zusammen, die auf dieselbe Audiodatei zeigen.

    Typisch: derselbe Song unter altem und neuem Pfad
    ('C:\\SqView\\MP3\\Afterparty\\X.mp3' und 'D:\\MP3\\Afterparty\\X.mp3').
    Der erste Eintrag bleibt der Song; leere Einstellungen fuellt er aus den
    weiteren, deren Historie haengt ueber '_aliases' am selben Song.
    Rueckgabe: (neue Songliste, [(behaltener Song, entfallener Song)]).
    """
    first: dict[str, dict] = {}
    pairs = []
    drop = set()
    for raw in songs:
        if not raw.get('_src'):
            continue
        key = os.path.normcase(raw['_src'])
        head = first.get(key)
        if head is None:
            first[key] = raw
            continue
        SqViewReader._merge_settings(head, raw)
        for flag in ('title_mark', 'label_check'):
            if not head.get(flag) and raw.get(flag):
                head[flag] = raw[flag]
        head.setdefault('_aliases', []).append(raw)
        head['_aliases'].extend(raw.get('_aliases', []))
        head.setdefault('_variants', []).extend(raw.get('_variants', []))
        drop.add(id(raw))
        pairs.append((head, raw))
    return [r for r in songs if id(r) not in drop], pairs


def _path_parts(path: str) -> list[str]:
    return [p for p in re.split(r"[\\/]+", path or "") if p]


def map_music_dirs(sqview_dirs: list, music_dir: str) -> list[str]:
    """Biegt die SqView-Musikordner (F6) auf den gewaehlten Musik-Ordner um.

    Beispiel: SqView 'C:\\sqview\\MP3\\Pattern', gewaehlt 'D:\\Daten\\MP3'
    -> 'D:\\Daten\\MP3\\Pattern'. Gesucht wird das laengste Ende des alten
    Pfads, das unter dem gewaehlten Ordner existiert oder auf ihn endet.
    Ordner, die sich nicht zuordnen lassen, fallen weg.
    """
    if not music_dir or not os.path.isdir(music_dir):
        return []
    root = os.path.normpath(music_dir)
    root_parts = [p.lower() for p in _path_parts(root)]
    result = []
    for d in sqview_dirs or []:
        parts = _path_parts(d)
        found = ""
        for start in range(1, len(parts)):          # Laufwerk nie mitnehmen
            tail = parts[start:]
            low = [p.lower() for p in tail]
            # a) Ende des alten Pfads liegt unter dem gewaehlten Ordner
            cand = os.path.join(root, *tail)
            if os.path.isdir(cand):
                found = cand
                break
            # b) gewaehlter Ordner ist selbst (ein Teil) des alten Pfads
            for k in range(len(low), 0, -1):
                if root_parts[-k:] == low[:k]:
                    cand = os.path.join(root, *tail[k:])
                    if os.path.isdir(cand):
                        found = cand
                    break
            if found:
                break
        if not found and os.path.isdir(d):
            found = os.path.normpath(d)
        if found and os.path.normcase(found) not in {os.path.normcase(r) for r in result}:
            result.append(found)
    return result


def _inside(path: str, dirs: list) -> bool:
    p = os.path.normcase(os.path.normpath(path))
    for d in dirs:
        d = os.path.normcase(os.path.normpath(d))
        if p == d or p.startswith(d.rstrip(os.sep) + os.sep):
            return True
    return False


def unlisted_audio(index: AudioFileIndex, dirs: list, songs: list) -> list[str]:
    """Audiodateien in dirs, die keinem SqView-Song zugeordnet sind (S3)."""
    used = {os.path.normcase(r['_src']) for r in songs if r.get('_src')}
    files = sorted({p for lst in index.by_name.values() for p in lst})
    return [p for p in files
            if os.path.normcase(p) not in used and _inside(p, dirs)]


def song_from_file(path: str) -> dict:
    """Song-Dict fuer eine Audiodatei ohne SqView-Eintrag (ohne Einstellungen)."""
    d = SqViewReader._make_song_dict(None, os.path.basename(path), path)  # self ungenutzt
    d['_src'] = path
    d['_how'] = ""
    d['_unlisted'] = True
    return d


def has_settings(raw: dict) -> bool:
    """True, wenn der Song eigene SqView-Einstellungen hat (Loop, Tempo, ...)."""
    for key, default in SqViewReader._SETTING_DEFAULTS.items():
        if raw.get(key, default) != default:
            return True
    return False


@dataclass
class VariantFile:
    song: dict           # Song-Dict der Migration
    stem: str            # Dateiname ohne Endung
    label_text: str      # Varianten-Bezeichnung ("High Key", "Instrumental")
    is_main: bool        # ohne Zusatz -> Hauptdatei-Kandidat
    has_entry: bool      # hat einen SqView-Eintrag
    has_settings: bool   # hat eigene SqView-Einstellungen


@dataclass
class VariantGroup:
    key: str
    title: str
    files: list = field(default_factory=list)
    status: str = OPEN
    default_main: int | None = None   # Index in files, None = getrennt lassen


def _lists():
    lists = zip_import.ImportLists.defaults()
    return (lists.modifiers.effective(), lists.labels.effective(),
            lists.roles.effective())


def group_variants(songs: list) -> list[VariantGroup]:
    """Fasst Dateien desselben Songs zu Variantengruppen zusammen.

    Gruppiert wird je Ordner nach Label+Nummer und Titel-Schluessel (ohne
    Zusatz). Nur Gruppen mit mindestens zwei Dateien werden geliefert.
    Vorschlag fuer die Hauptdatei:
      1. genau eine Datei ohne Zusatz (CLEAR),
      2. sonst genau eine Datei mit SqView-Eintrag (ENTRY),
      3. sonst keine (OPEN -> getrennt lassen).
    """
    modmap, labelmap, rolemap = _lists()
    buckets: dict[str, list] = {}
    order = []
    for raw in songs:
        src = raw.get('_src')
        if not src:
            continue
        stem = file_stem(src)
        parsed = song_match.parse_name(stem)
        lk = label_key(parsed.label_name, parsed.number)
        skey = zip_import.song_key(stem, modmap, labelmap, rolemap)
        if not lk and not skey:
            continue
        key = "|".join([os.path.normcase(os.path.dirname(src)),
                        "".join(lk) if lk else "", skey])
        if key not in buckets:
            buckets[key] = []
            order.append(key)
        cls = zip_import.classify_audio(stem, modmap, labelmap, rolemap)
        buckets[key].append(VariantFile(
            song=raw, stem=stem, label_text=cls['label_text'],
            is_main=cls['is_main'], has_entry=not raw.get('_unlisted'),
            has_settings=has_settings(raw)))
    groups = []
    for key in order:
        files = buckets[key]
        if len(files) < 2:
            continue
        files.sort(key=lambda f: (not f.is_main, f.stem.lower()))
        g = VariantGroup(key=key, title=_group_title(files), files=files)
        mains = [i for i, f in enumerate(files) if f.is_main]
        if len(mains) == 1:
            g.status, g.default_main = CLEAR, mains[0]
        else:
            pool = mains or range(len(files))
            entries = [i for i in pool if files[i].has_entry]
            if len(entries) == 1:
                g.status, g.default_main = ENTRY, entries[0]
        groups.append(g)
    return groups


def _group_title(files: list) -> str:
    """Anzeigename einer Gruppe: Hauptkandidat, sonst Name ohne Klammerzusatz."""
    for f in files:
        if f.is_main:
            return f.stem
    base, _mod = zip_import.strip_modifier(files[0].stem)
    return base.strip(" -") or files[0].stem


def apply_variants(songs: list, groups: list, choices: dict | None = None):
    """Fuehrt die Variantengruppen zusammen.

    choices: {group.key: Index der Hauptdatei oder None (getrennt lassen)}.
    Fehlt eine Gruppe darin (oder ist choices None), gilt der Vorschlag.

    Die Hauptdatei behaelt ihren Song-Dict und bekommt
      '_variants': [(Bezeichnung, Quellpfad)], '_aliases': [Song-Dicts der
      Varianten] (fuer die Zuordnung von Historie/Listen).
    Hat die Hauptdatei keine eigenen Einstellungen, aber genau eine Variante,
    uebernimmt sie deren Einstellungen ('_settings_from').
    Rueckgabe: (neue Songliste, Anzahl zusammengefuehrter Gruppen).
    """
    choices = choices or {}
    drop = set()
    merged = 0
    for g in groups:
        main = choices.get(g.key, g.default_main)
        if main is None or not (0 <= main < len(g.files)):
            continue
        head = g.files[main]
        rest = [f for i, f in enumerate(g.files) if i != main]
        raw = head.song
        raw.setdefault('_variants', [])
        raw.setdefault('_aliases', [])
        for f in rest:
            raw['_variants'].append((f.label_text, f.song['_src']))
            raw['_aliases'].append(f.song)
            drop.add(id(f.song))
        if not head.has_settings:
            with_settings = [f for f in rest if f.has_settings]
            if len(with_settings) == 1:
                donor = with_settings[0].song
                for key in SqViewReader._SETTING_DEFAULTS:
                    raw[key] = donor.get(key, raw.get(key))
                raw['_settings_from'] = donor['_src']
        merged += 1
    return [r for r in songs if id(r) not in drop], merged


def collect_songs(reader: SqViewReader, music_dir: str,
                  scope: str = AudioScope.DEFAULT):
    """Liest alle Songs der Quelle und ordnet die Audiodateien zu.

    Rueckgabe (songs, index, dirs, extra): songs = SqView-Songs plus bei
    AudioScope.ALL die uebrigen Dateien der Musikordner; dirs = durchsuchte
    Musikordner (F6); extra = Anzahl der Dateien ohne SqView-Eintrag.
    """
    songs = reader.read_all_song_paths()
    index = AudioFileIndex.build(music_dir)
    assign_audio(songs, index)
    dirs, extra = [], 0
    if scope == AudioScope.ALL and len(index):
        dirs = map_music_dirs(reader.get_music_dirs(), music_dir)
        if not dirs:
            dirs = [music_dir]
        new = [song_from_file(p) for p in unlisted_audio(index, dirs, songs)]
        extra = len(new)
        songs.extend(new)
    return songs, index, dirs, extra


def scan_groups(sqview_db_path: str, music_dir: str,
                scope: str = AudioScope.DEFAULT) -> list[VariantGroup]:
    """Vorab-Lauf fuer den Dialog: Variantengruppen ohne etwas zu schreiben."""
    reader = SqViewReader(sqview_db_path)
    try:
        songs, _index, _dirs, _extra = collect_songs(reader, music_dir, scope)
    finally:
        reader.close()
    return group_variants(songs)
