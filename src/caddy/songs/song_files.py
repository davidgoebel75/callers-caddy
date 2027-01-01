"""Gleichnamige Song-Dateien in den Musikpfaden finden (intern#245).

Die Datenbank kennt zu einem Song nur den Pfad relativ zu einem Musikpfad,
nicht den Musikpfad selbst. PathManager.find_song_file() nimmt den ersten
Treffer. Liegt unter demselben relativen Pfad in zwei Musikpfaden je eine
Datei, spielt also immer die aus dem frueheren.
"""
import os
from dataclasses import dataclass

QT_FREE = True

# Breiter als zip_import.AUDIO_EXTENSIONS: hier zaehlt, was in der Datenbank
# stehen kann, nicht was der Import anbietet.
SCAN_EXTENSIONS = (".mp3", ".wav", ".flac", ".ogg", ".aiff", ".aif",
                   ".au", ".caf", ".w64")

OUTSIDE = "outside"      # in keinem Musikpfad, wird spaeter nicht gefunden
SHADOWED = "shadowed"    # spaeter spielt eine andere Datei


@dataclass(frozen=True)
class SameNameFiles:
    """Ein Song, zu dem mehrere Dateien passen."""
    song_id: int
    filename: str      # wie in der Datenbank (nach dem Re-index)
    files: tuple       # absolute Pfade, fruehere Musikpfade zuerst
    played: str        # die Datei, die gespielt wird; "" = keine


def _posix(path: str) -> str:
    return path.replace("\\", "/")


def _path_key(path: str) -> str:
    return os.path.normcase(os.path.abspath(path))


def same_file(a: str, b: str) -> bool:
    try:
        return os.path.samefile(a, b)
    except OSError:
        return _path_key(a) == _path_key(b)


def build_index(music_dirs, on_dir=None, cancelled=lambda: False):
    """Dateiname (klein) -> [(relativer Pfad mit '/', absoluter Pfad), ...].

    Fruehere Musikpfade stehen vorn. Ueberlappen sich Musikpfade, zaehlt eine
    Datei nur einmal, unter dem ersten. Abgebrochen: None.
    """
    index, seen = {}, set()
    for base in music_dirs:
        if not base or not os.path.isdir(base):
            continue
        base = os.path.normpath(base)
        if on_dir:
            on_dir(base)
        for root, _dirs, files in os.walk(base):
            if cancelled():
                return None
            for name in files:
                if not name.lower().endswith(SCAN_EXTENSIONS):
                    continue
                path = os.path.join(root, name)
                key = _path_key(path)
                if key in seen:
                    continue
                seen.add(key)
                index.setdefault(name.lower(), []).append(
                    (_posix(os.path.relpath(path, base)), path))
    return index


def _keeps_played_file(find_song_file, old: str, new: str) -> bool:
    """False, wenn unter dem neuen Pfad eine andere Datei spielte als bisher.

    Kommt bei ueberlappenden Musikpfaden vor (N, M, M/P): 'a.mp3' spielt
    M/P/a.mp3, 'P/a.mp3' dagegen N/P/a.mp3.
    """
    before = find_song_file(old)
    if not before:
        return True
    after = find_song_file(new)
    return bool(after) and same_file(before, after)


def match_songs(songs, index, find_song_file):
    """Ordnet Songs ihren Dateien zu.

    songs: [(song_id, filename)]; find_song_file: wie im PathManager.
    Returns (updates, same_name, missing):
      updates:   [(song_id, neuer relativer Pfad)], nur wo er eindeutig ist
      same_name: [SameNameFiles]
      missing:   Zahl der Songs ohne Ordnerangabe, zu denen keine Datei passt
    """
    updates, same_name, missing = [], [], 0
    for song_id, filename in songs:
        stored = _posix(filename or "")
        hits = index.get(stored.rsplit("/", 1)[-1].lower(), [])
        if "/" in stored:
            # Der Ordner steht fest: nur derselbe Pfad in einem anderen
            # Musikpfad ist eine Verwechslung.
            hits = [h for h in hits if h[0].lower() == stored.lower()]
        elif not hits:
            missing += 1
            continue
        elif len({rel for rel, _path in hits}) == 1:
            rel = hits[0][0]
            if rel.lower() != stored.lower() and _keeps_played_file(
                    find_song_file, stored, rel):
                stored = rel
                updates.append((song_id, stored))
        if len(hits) > 1:
            same_name.append(SameNameFiles(
                song_id, stored, tuple(path for _rel, path in hits),
                find_song_file(stored) or ""))
    return updates, same_name, missing


def check_chosen_file(paths, filepath: str):
    """Findet Callers Caddy die gewaehlte Datei spaeter wieder?

    Die Datei darf noch fehlen (geplante Kopie), dann zaehlt ihr Ort.
    Returns (None, "") wenn ja, sonst (OUTSIDE, "") oder (SHADOWED, Pfad der
    Datei, die stattdessen spielt).
    """
    rel = paths.to_relative_filename(filepath)
    played = paths.find_song_file(rel)
    if not played:
        inside = any(_path_key(os.path.join(d, rel)) == _path_key(filepath)
                     for d in paths.music_dirs)
        return (None, "") if inside else (OUTSIDE, "")
    if same_file(played, filepath):
        return None, ""
    return SHADOWED, played
