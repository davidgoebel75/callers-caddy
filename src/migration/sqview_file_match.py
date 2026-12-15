"""SqView-Migration: Titel zerlegen und verschobene/umbenannte Audiodateien
wiederfinden (intern#307 W7, S5).

Nutzt die gemeinsame Match-Basis `song_match` (Dateiname -> Titel/Label/Nummer)
statt eigener Heuristiken, damit Verbesserungen dort auch hier wirken.
GUI-frei und ohne Qt, damit eigenstaendig testbar.
"""

from __future__ import annotations

import os
import re
import sqlite3

import song_match
from migration.sqview_reader import SqViewReader, parse_sqview_name

# Vorsatz vor dem eigentlichen Namen, den SqView-Nutzer gern ergaenzen oder
# beim Umbenennen wieder entfernen: "N , ", Tracknummer "07 - " / "1 ".
_PREFIX = re.compile(r"^(N\s*,\s*|\d{1,2}\s*-?\s+)")
# Gesungene/gecallte Fassung (Vocal, Demo, "Called by", Labelnummer mit V wie
# "503V"): darf nie auf die Instrumental-Datei zeigen (und umgekehrt).
_VOCAL = re.compile(r"\b(vocals?|voc|called|demo)\b|\d+V\b", re.IGNORECASE)


# Mindest-Titelaehnlichkeit, wenn eine Datei ueber Label+Nummer gefunden wird.
LABEL_TITLE_MIN_SIMILARITY = 0.6


def file_stem(filename: str) -> str:
    """Dateiname ohne Ordner/Endung, SqView-Apostroph-Escape aufgeloest."""
    base = re.split(r"[\\/]", filename or "")[-1]
    return SqViewReader.clean_text(os.path.splitext(base)[0]).strip()


def parse_song_name(filename: str) -> song_match.ParsedName:
    """Titel/Label/Nummer aus einem SqView-Dateinamen (W7)."""
    stem = file_stem(filename)
    parsed = parse_sqview_name(stem)
    if not parsed.title:
        parsed.title = stem
    return parsed


def label_key(label_name: str, number: str):
    """Vergleichsschluessel fuer Label+Nummer ('SIR', '0350' == 'sir', '350')."""
    name = re.sub(r"[^a-z0-9+]", "", (label_name or "").lower())
    num = (number or "").strip().lstrip("0").lower()
    if not name or not num:
        return None
    return (name, num)


def _is_vocal(stem: str) -> bool:
    return bool(_VOCAL.search(stem))


class AudioFileIndex:
    """Index aller abspielbaren Dateien unter einer Wurzel.

    find() sucht zuerst ueber den exakten Dateinamen (wie bisher); erst wenn
    das nichts liefert, ueber Label+Nummer, die kompakte Schreibweise und
    ohne Vorsatz ("07 - ", "N , "). Unscharfe Treffer werden nur akzeptiert,
    wenn die Datei noch keinem anderen Song gehoert und Vocal/Instrumental
    zusammenpassen.
    """

    def __init__(self):
        self.by_name: dict[str, list[str]] = {}
        self._by_label: dict[tuple, list[str]] = {}
        self._by_compact: dict[str, list[str]] = {}
        self._claimed: set[str] = set()

    @classmethod
    def build(cls, root: str) -> "AudioFileIndex":
        idx = cls()
        if not root or not os.path.isdir(root):
            return idx
        for dirpath, _dirs, files in os.walk(root):
            for f in files:
                if SqViewReader.is_supported_audio(f):
                    idx.add(os.path.join(dirpath, f))
        return idx

    def add(self, full: str):
        f = os.path.basename(full)
        for key in {f.lower(), SqViewReader.clean_text(f).lower()}:
            self._append(self.by_name, key, full)
        stem = file_stem(f)
        parsed = parse_sqview_name(stem)
        lk = label_key(parsed.label_name, parsed.number)
        if lk:
            self._append(self._by_label, lk, full)
        for variant in (stem, _PREFIX.sub("", stem)):
            ck = song_match.compact_title(variant)
            if ck:
                self._append(self._by_compact, ck, full)

    @staticmethod
    def _append(index: dict, key, full: str):
        lst = index.setdefault(key, [])
        if full not in lst:
            lst.append(full)

    def __len__(self):
        return len({p for lst in self.by_name.values() for p in lst})

    def direct_candidates(self, filename: str) -> list[str]:
        return (self.by_name.get(filename.lower())
                or self.by_name.get(SqViewReader.clean_text(filename).lower())
                or [])

    def claim(self, path: str):
        """Merkt eine Datei als vergeben (direkter Treffer eines Songs)."""
        if path:
            self._claimed.add(os.path.normcase(path))

    def find_fuzzy(self, filename: str,
                   only_dir: str = "") -> tuple[str, str]:
        """Unscharfe Suche fuer einen nicht direkt gefundenen Song.

        only_dir: nur Dateien in einem Ordner dieses Namens (Ordner des
        alten SqView-Pfads); andere werden weder genommen noch reserviert.
        Rueckgabe (pfad, weg) mit weg in 'label' | 'spelling' | 'prefix',
        oder ('', '') ohne eindeutigen freien Treffer.
        """
        stem = file_stem(filename)
        vocal = _is_vocal(stem)
        parsed = parse_sqview_name(stem)
        lk = label_key(parsed.label_name, parsed.number)
        steps = []
        if lk:
            steps.append(("label", self._by_label.get(lk, [])))
        steps.append(("spelling",
                      self._by_compact.get(song_match.compact_title(stem), [])))
        stripped = _PREFIX.sub("", stem)
        if stripped != stem:
            steps.append(("prefix", self._by_compact.get(
                song_match.compact_title(stripped), [])))
        want_title = _PREFIX.sub("", parsed.title or stem)
        for how, cands in steps:
            free = [c for c in cands
                    if os.path.normcase(c) not in self._claimed
                    and _is_vocal(file_stem(c)) == vocal]
            if how == "label":
                # Gleiche Nummer allein reicht nicht (Tippfehler, Doppel-
                # belegung): der Titel muss auch grob passen.
                free = [c for c in free if song_match.title_similarity(
                    want_title, _PREFIX.sub("", parse_sqview_name(
                        file_stem(c)).title)) >= LABEL_TITLE_MIN_SIMILARITY]
            if only_dir:
                free = [c for c in free if os.path.basename(
                    os.path.dirname(c)).lower() == only_dir.lower()]
            if len(free) == 1:
                self.claim(free[0])
                return free[0], how
        return "", ""


def read_record_catalog(utility_db_path: str) -> dict:
    """Liest den SqView-Plattenkatalog (utility.db, Tabelle sqrecord).

    Rueckgabe {label_key: {'title', 'caller', 'company'}}. Fehlt die Datei
    oder die Tabelle, ist das Ergebnis leer.
    """
    if not utility_db_path or not os.path.isfile(utility_db_path):
        return {}
    catalog = {}
    con = sqlite3.connect(utility_db_path)
    con.text_factory = lambda b: b.decode("cp1252", errors="replace")
    try:
        rows = con.execute(
            "SELECT label, title, caller, company FROM sqrecord").fetchall()
    except sqlite3.Error:
        rows = []
    finally:
        con.close()
    for label, title, caller, company in rows:
        name, number = song_match.split_label_number(label or "")
        key = label_key(name, number)
        if key and key not in catalog:
            catalog[key] = {
                "title": SqViewReader.clean_text(title or "").strip(),
                "caller": (caller or "").strip(),
                "company": (company or "").strip(),
            }
    return catalog
