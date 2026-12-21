"""SqView-Playlists und -Markierungen fuer die Migration (intern#307 P1/P2).

P2: SqView-M3U-Dateien werden zu Callers-Caddy-Playlists (`MODUS ZAEHLER NAME`,
siehe `caddy.songs.playlist_file`). Die Eintraege zeigen auf alte SqView-Pfade
(`C:\\sqview\\...`); sie werden ueber den Pfad-Index der Migration auf die neuen
Songs abgebildet. Varianten sind in CC ein Song: jeder Song steht pro Playlist
nur einmal drin, an der Stelle seines ersten Auftretens (Entscheidung David).

P1: Die SqView-Listen 1-3 (`markext*`) sind Markierungen, keine geordneten
Listen. Sie werden als Genre "SqView Liste N" uebernommen (Entscheidung David).

Gesucht wird nur oben in wenigen Ordnern (SqView-Wurzel, deren
Playlist-Ordner, Musik-Ordner), damit private Unterordner unberuehrt bleiben.
"""
from __future__ import annotations

import os
import re
from collections import Counter
from dataclasses import dataclass, field

from caddy.songs import playlist_file
from caddy.songs.playlist_file import PlaylistLine
from migration.sqview_reader import SqViewReader
import song_types

QT_FREE = True

M3U_EXTENSIONS = (".m3u", ".m3u8")
TARGET_SUBDIR = "SqView"
_BAD_NAME_CHARS = re.compile(r'[<>:"/\\|?*\x00-\x1f]')


@dataclass(frozen=True)
class SongRef:
    """Was eine Playlist-Zeile ueber den Ziel-Song wissen muss."""
    title: str
    filename: str
    is_pattern: bool
    is_singing: bool
    loop_in: float = 0.0
    loop_out: float = 0.0


@dataclass
class ConvertedPlaylist:
    source: str                 # M3U-Pfad
    target: str                 # relativer Zielpfad unter playlists/
    lines: list = field(default_factory=list)      # PlaylistLine
    missing: list = field(default_factory=list)    # nicht gefundene Eintraege
    duplicates: int = 0         # weggelassene Mehrfach-Eintraege


# --------------------------------------------------------------------------
# Suchen
# --------------------------------------------------------------------------

def sqview_root(sqview_db_path: str, music_dir: str) -> str:
    """Wurzel der SqView-Installation: gemeinsamer Elternordner von DB und
    Musik-Ordner. Ist das nur ein Laufwerk, gilt der Ordner der DB."""
    db_dir = os.path.dirname(os.path.abspath(sqview_db_path))
    if music_dir and os.path.isdir(music_dir):
        try:
            common = os.path.commonpath([db_dir, os.path.abspath(music_dir)])
        except ValueError:          # verschiedene Laufwerke
            common = ""
        if common and os.path.dirname(common) != common:
            return common
    return db_dir


def _m3u_in(folder: str) -> list[str]:
    try:
        names = sorted(os.listdir(folder), key=str.lower)
    except OSError:
        return []
    return [os.path.join(folder, n) for n in names
            if n.lower().endswith(M3U_EXTENSIONS)
            and os.path.isfile(os.path.join(folder, n))]


def find_m3u_files(root: str, music_dirs: list[str]) -> list[str]:
    """M3U-Dateien direkt in der Wurzel, in deren Unterordnern `Playlist*`
    und direkt in den Musik-Ordnern (nicht rekursiv)."""
    folders = [root]
    try:
        folders += [os.path.join(root, n) for n in sorted(os.listdir(root), key=str.lower)
                    if n.lower().startswith("playlist")
                    and os.path.isdir(os.path.join(root, n))]
    except OSError:
        pass
    folders += [d for d in music_dirs or [] if d]
    seen, result = set(), []
    for folder in folders:
        for path in _m3u_in(folder):
            key = os.path.normcase(os.path.abspath(path))
            if key not in seen:
                seen.add(key)
                result.append(path)
    return result


# --------------------------------------------------------------------------
# Lesen und Umwandeln
# --------------------------------------------------------------------------

def read_m3u(path: str) -> list[str]:
    """Pfad-Zeilen einer M3U (ohne #-Zeilen). utf-8 (mit/ohne BOM), sonst cp1252."""
    with open(path, "rb") as f:
        raw = f.read()
    try:
        text = raw.decode("utf-8-sig")
    except UnicodeDecodeError:
        text = raw.decode("cp1252", errors="replace")
    return [s for s in (line.strip() for line in text.splitlines())
            if s and not s.startswith("#")]


def resolve_entry(entry: str, path_to_id: dict):
    """Song-ID zu einer M3U-Zeile: erst Vollpfad, dann Dateiname; je auch in
    SqViews DB-Schreibweise fuer den Apostroph ([¤])."""
    key = SqViewReader.path_key(entry)
    name = key.rsplit("\\", 1)[-1]
    for cand in (key, name, key.replace("'", "[¤]"), name.replace("'", "[¤]")):
        song_id = path_to_id.get(cand)
        if song_id is not None:
            return song_id
    return None


def song_line_name(ref: SongRef, title_counts: Counter) -> str:
    """Titel, wenn er eindeutig ist (so schreibt CC selbst), sonst Dateiname.
    CC sucht beim Laden erst nach Titel, dann nach Dateiname."""
    if ref.title.strip() and title_counts[ref.title] == 1:
        return ref.title
    return ref.filename


def play_mode(ref: SongRef) -> song_types.PlayMode:
    """Wie CC beim Einfuegen (PlaylistManagerWidget._make_entry): Patter
    loopt; ein PS-Song ohne Loop-Punkte spielt einmal durch. Die Dauer ist
    hier unbekannt, jedes Loop-Out zaehlt also als Loop-Punkt."""
    mode = song_types.play_mode(ref.is_pattern, ref.is_singing)
    pure_patter = ref.is_pattern and not ref.is_singing
    if not pure_patter and not song_types.has_loop_points(
            ref.loop_in or 0.0, ref.loop_out or 0.0, 0):
        mode = song_types.PlayMode.ONCE
    return mode


def convert_m3u(entries: list[str], path_to_id: dict, songs: dict,
                title_counts: Counter) -> tuple[list, list, int]:
    """M3U-Zeilen -> (PlaylistLines, fehlende Eintraege, Anzahl Dubletten)."""
    lines, missing, seen, dupes = [], [], set(), 0
    for entry in entries:
        song_id = resolve_entry(entry, path_to_id)
        ref = songs.get(song_id) if song_id is not None else None
        if ref is None:
            missing.append(entry)
            continue
        if song_id in seen:
            dupes += 1
            continue
        seen.add(song_id)
        lines.append(PlaylistLine(str(play_mode(ref)), 0, 0,
                                  song_line_name(ref, title_counts)))
    return lines, missing, dupes


def target_path(m3u_path: str, root: str) -> str:
    """Relativer Zielpfad unter playlists/: SqView/<Ordner>/<Name>.txt."""
    folder = os.path.dirname(os.path.abspath(m3u_path))
    try:
        rel = os.path.relpath(folder, root)
    except ValueError:
        rel = os.path.basename(folder)
    if rel.startswith(".."):
        rel = os.path.basename(folder)
    stem = _BAD_NAME_CHARS.sub("_", os.path.splitext(os.path.basename(m3u_path))[0]).strip()
    parts = [TARGET_SUBDIR] + [p for p in rel.replace("\\", "/").split("/")
                               if p and p != "."]
    return "/".join(parts + [(stem or "Playlist") + ".txt"])


def convert_all(m3u_files: list[str], root: str, path_to_id: dict,
                songs: dict) -> list[ConvertedPlaylist]:
    """Alle M3U umwandeln. Gleiche Zielnamen bekommen ' (2)', ' (3)' ..."""
    title_counts = Counter(r.title for r in songs.values())
    used, result = set(), []
    for path in m3u_files:
        try:
            entries = read_m3u(path)
        except OSError:
            entries = []
        lines, missing, dupes = convert_m3u(entries, path_to_id, songs, title_counts)
        target = target_path(path, root)
        base, n = target[:-4], 2
        while target.lower() in used:
            target = f"{base} ({n}).txt"
            n += 1
        used.add(target.lower())
        result.append(ConvertedPlaylist(path, target, lines, missing, dupes))
    return result


def write_playlist(playlists_dir: str, pl: ConvertedPlaylist) -> str:
    dest = os.path.join(playlists_dir, *pl.target.split("/"))
    os.makedirs(os.path.dirname(dest), exist_ok=True)
    playlist_file.write(dest, pl.lines)
    return dest


# --------------------------------------------------------------------------
# Markierungen (markext1-3)
# --------------------------------------------------------------------------

def mark_song_ids(marks: dict, path_to_id: dict) -> tuple[dict, int]:
    """{Listennummer: [Pfade]} -> ({Listennummer: [Song-IDs]}, nicht gefunden)."""
    result, missing = {}, 0
    for list_no, paths in sorted(marks.items()):
        ids = []
        for p in paths:
            song_id = resolve_entry(p, path_to_id)
            if song_id is None:
                missing += 1
            elif song_id not in ids:
                ids.append(song_id)
        if ids:
            result[list_no] = ids
    return result, missing
