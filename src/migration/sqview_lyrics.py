"""SqView-Migration: Lyrics (intern#307 L1, L3, L4).

- L1: SqView verknuepft Lyrics teils mit `[db]LABEL` statt mit einer Datei.
  Der Text steht dann in `utility.db`, Tabelle `cuesheet`, als Pseudo-HTML mit
  den Markern `[header]...</FONT><P>` und `[lyrics]...</SPAN>`. Daraus wird
  eine HTML-Datei im Format der SqView-Download-Cuesheets erzeugt
  (`<P CLASS="hdr">`, `<FONT CLASS="lyrics"><L>`, `cuesheet2.css`), das der
  CC-Lyrics-Viewer bereits anzeigt.
- L3: Welche Lyrics uebernommen werden, waehlt der Nutzer (LyricsScope).
- L4: Office-Sperrdateien (`~$...`) sind keine Lyrics.

GUI-frei und ohne Qt, damit eigenstaendig testbar.
"""

from __future__ import annotations

import html
import os
import re
import sqlite3

import song_match
from migration.sqview_file_match import label_key
from migration.sqview_reader import SqViewReader

DB_LINK_PREFIX = "[db]"
CUESHEET_CSS = "cuesheet2.css"


class LyricsScope:
    """Umfang der Lyrics-Uebernahme (Auswahl im Migrationsdialog, L3/F4)."""
    LINKED = "linked"       # nur in SqView verknuepfte (marry)
    MATCHED = "matched"     # verknuepfte + per Namen gefundene (Standard)
    ALL = "all"             # ganze Lyrics-Bibliothek kopieren

    DEFAULT = MATCHED
    VALUES = (LINKED, MATCHED, ALL)


def is_office_lock(path: str) -> bool:
    """True fuer Office-Sperrdateien wie `~$Song.docx` (L4)."""
    base = re.split(r"[\\/]", path or "")[-1]
    return base.startswith("~$")


def is_db_link(link: str) -> bool:
    """True, wenn eine marry-Verknuepfung auf utility.db zeigt (`[db]LABEL`)."""
    return (link or "").strip().lower().startswith(DB_LINK_PREFIX)


def db_link_key(link: str):
    """label_key zu einer `[db]LABEL`-Verknuepfung ('[db]RYL 0259')."""
    label = (link or "").strip()[len(DB_LINK_PREFIX):].strip()
    name, number = song_match.split_label_number(label)
    return label_key(name, number)


def read_db_cuesheets(utility_db_path: str) -> dict:
    """Liest `utility.db.cuesheet`: {label_key: (label, text)}.

    Fehlt die Datei oder die Tabelle, ist das Ergebnis leer.
    """
    if not utility_db_path or not os.path.isfile(utility_db_path):
        return {}
    con = sqlite3.connect(utility_db_path)
    con.text_factory = lambda b: b.decode("cp1252", errors="replace")
    try:
        rows = con.execute("SELECT label, cuesheet FROM cuesheet").fetchall()
    except sqlite3.Error:
        rows = []
    finally:
        con.close()
    result = {}
    for label, text in rows:
        name, number = song_match.split_label_number(label or "")
        key = label_key(name, number)
        if key and text and key not in result:
            result[key] = ((label or "").strip(), text)
    return result


# Marker im utility.db-Pseudo-HTML
# Ein Header endet je nach SqView-Version mit "</FONT><P>" oder nur mit "<BR>".
_HEADER = re.compile(r"\[header\](.*?)(?:</FONT>\s*(?:<P>)?|<P>|<BR\s*/?>)",
                     re.IGNORECASE | re.DOTALL)
# Endet am naechsten </SPAN>, aber nie ueber den naechsten Marker hinaus.
_LYRICS = re.compile(
    r"\[lyrics\]((?:(?!\[lyrics\]|\[header\]|\x00).)*?)</SPAN>",
    re.IGNORECASE | re.DOTALL)
# Lyrics-Zeile ohne schliessendes </SPAN>: endet am Zeilenumbruch.
_LYRICS_LINE = re.compile(r"\[lyrics\](.*?)(?=<BR\b|\n|$)", re.IGNORECASE)
# Uebrige FONT/SPAN-Tags sind Reste der SqView-Formatierung und oft nicht
# ausbalanciert; ein offenes Inline-Tag wuerde im Viewer bis zum Ende wirken.
_STRAY = re.compile(r"</?(FONT|SPAN|NOBR|BODY|HTML)\b[^>]*>", re.IGNORECASE)
_TOKEN = "\x00{}\x00"


def cuesheet_to_html(text: str, title: str, label: str, artist: str = "") -> str:
    """Wandelt einen utility.db-Cuesheet in eine HTML-Datei im Format der
    SqView-Download-Cuesheets um (L1)."""
    body = SqViewReader.clean_text(text or "")
    parts = []

    def keep(fragment: str) -> str:
        parts.append(fragment)
        return _TOKEN.format(len(parts) - 1)

    body = _HEADER.sub(
        lambda m: keep(f'<P CLASS="hdr">{_STRAY.sub("", m.group(1)).strip()}</P>'),
        body)
    body = _LYRICS.sub(
        lambda m: keep('<FONT CLASS="lyrics"><L>'
                       f'{_STRAY.sub("", m.group(1))}</L></FONT>'),
        body)
    body = _LYRICS_LINE.sub(
        lambda m: keep('<FONT CLASS="lyrics"><L>'
                       f'{_STRAY.sub("", m.group(1))}</L></FONT>'),
        body)
    body = _STRAY.sub("", body)
    for i in reversed(range(len(parts))):
        body = body.replace(_TOKEN.format(i), parts[i])

    t, lab, art = (html.escape(s or "") for s in (title, label, artist))
    head = f'<FONT CLASS="title">{t}</FONT>'
    if lab:
        head += f'&nbsp;&nbsp;<NOBR><FONT CLASS="label">({lab})</FONT></NOBR>'
    if art:
        head += f'&nbsp;&nbsp;<NOBR><FONT CLASS="artist">{art}</FONT></NOBR>'
    return (
        "<HTML><HEAD><META charset=\"utf-8\">"
        f"<TITLE>{t} - {lab}</TITLE>\n"
        f'<LINK rel="STYLESHEET" type="text/css" HREF="{CUESHEET_CSS}"></HEAD>\n'
        f"<BODY>\n{head}<br>{body}\n</BODY></HTML>\n"
    )


_BAD_CHARS = re.compile(r'[<>:"/\\|?*\x00-\x1f]')


def db_lyrics_filename(label: str, title: str) -> str:
    """Dateiname fuer erzeugte Lyrics: 'LABEL - Titel.html' (Windows-sicher)."""
    name = " - ".join(p for p in ((label or "").strip(),
                                  (title or "").strip()) if p)
    name = _BAD_CHARS.sub("_", name).strip(" .") or "lyrics"
    return name[:150] + ".html"


def read_cuesheet_catalog(sqview_db_path: str) -> dict:
    """Liest den Lyrics-Katalog `sqview.db.cuesheet` (L5).

    Rueckgabe {label_key: [(titel, dateiname_ohne_endung)]}. SqView fuehrt dort
    zu jedem Label die Lyrics-Datei; das ist ein sichererer Index als die
    Titel-Heuristik. Fehlt die Tabelle, ist das Ergebnis leer.
    """
    if not sqview_db_path or not os.path.isfile(sqview_db_path):
        return {}
    con = sqlite3.connect(f"file:{sqview_db_path}?mode=ro", uri=True)
    con.text_factory = lambda b: b.decode("cp1252", errors="replace")
    try:
        rows = con.execute("SELECT label, title, path FROM cuesheet").fetchall()
    except sqlite3.Error:
        rows = []
    finally:
        con.close()
    result: dict = {}
    for label, title, path in rows:
        name, number = song_match.split_label_number((label or "").strip())
        key = label_key(name, number)
        base = re.split(r"[\\/]", path or "")[-1]
        stem = os.path.splitext(base)[0].strip()
        if key and stem:
            result.setdefault(key, []).append(((title or "").strip(), stem))
    return result


def _title_fits(title: str, cat_title: str) -> bool:
    """Passt der Song-Titel zum Katalog-Titel? Tippfehler und Zusaetze wie
    'The ...' oder '... Us' sind erlaubt, ein anderer Song unter demselben
    Label (Rueckseite, eigener Text) nicht."""
    a, b = song_match.compact_title(title), song_match.compact_title(cat_title)
    if not a or not b:
        return False
    short, long_ = sorted((a, b), key=len)
    if len(short) >= 6 and short in long_:
        return True
    return (song_match.title_similarity(title, cat_title)
            >= song_match.SAME_TITLE_MIN_SIMILARITY)


def match_catalog(label_name: str, number: str, title: str,
                  catalog: dict, lyrics_index: dict) -> str:
    """Sucht die Lyrics-Datei eines Songs ueber den SqView-Katalog (L5).

    Treffer nur ueber Label+Nummer UND passenden Titel: Unter einem Label
    fuehrt der Katalog auch Rueckseiten oder einen anderen Song, und eigene
    Texte (anderer Titel auf derselben Musik) brauchen ihre eigene Datei.
    Rueckgabe: Dateiname im Lyrics-Ordner oder ''.
    """
    entries = catalog.get(label_key(label_name, number)) if catalog else None
    if not entries:
        return ""
    for cat_title, stem in entries:
        if not _title_fits(title or "", cat_title):
            continue
        for key in (stem.lower(), SqViewReader.clean_text(stem).lower()):
            fname = lyrics_index.get(key)
            if fname:
                return fname
    return ""
