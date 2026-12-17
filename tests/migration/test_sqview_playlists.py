"""SqView-Migration: Playlists und Markierungen (intern#307 P1/P2).
Alle Namen frei erfunden."""
import os
import sqlite3
from collections import Counter

from caddy.songs import playlist_file
from migration import sqview_playlists as sp
from migration.sqview_playlists import SongRef
from migration.sqview_reader import SqViewReader

PK = SqViewReader.path_key

SONGS = {
    1: SongRef("Blue Hills", "Singing Calls/XX 101 - Blue Hills.mp3", False, True),
    2: SongRef("Fast Road", "Pattern/Fast Road.mp3", True, False),
    3: SongRef("Twin", "Pattern/Twin A.mp3", True, False),
    4: SongRef("Twin", "Pattern/Twin B.mp3", True, False),
}
PATHS = {
    PK(r"C:\sqview\MP3\Singing Calls\XX 101 - Blue Hills.mp3"): 1,
    PK(r"C:\sqview\MP3\Singing Calls\XX 101 - Blue Hills BGV.mp3"): 1,  # Variante
    "xx 101 - blue hills.mp3": 1,
    PK(r"C:\sqview\MP3\Pattern\Fast Road.mp3"): 2,
    "fast road.mp3": 2,
    PK(r"C:\sqview\MP3\Pattern\Twin A.mp3"): 3,
    PK(r"C:\sqview\MP3\Pattern\Twin B.mp3"): 4,
}


def test_resolve_entry_full_path_case_and_filename_fallback():
    assert sp.resolve_entry(r"C:\SqView\MP3\Pattern\FAST ROAD.mp3", PATHS) == 2
    # relativer oder umgezogener Pfad -> Dateiname
    assert sp.resolve_entry(r"MP3\Pattern\Fast Road.mp3", PATHS) == 2
    assert sp.resolve_entry(r"E:\Neu\fast road.mp3", PATHS) == 2
    assert sp.resolve_entry(r"D:\Musik\Unbekannt.mp3", PATHS) is None
    # SqView-DB schreibt den Apostroph als [¤]
    paths = {PK(r"C:\sqview\MP3\I[¤]ll Go.mp3"): 7}
    assert sp.resolve_entry(r"C:\SqView\MP3\I'll Go.mp3", paths) == 7


def test_convert_dedupes_variants_keeps_first_position():
    entries = [r"C:\sqview\MP3\Pattern\Fast Road.mp3",
               r"C:\sqview\MP3\Singing Calls\XX 101 - Blue Hills.mp3",
               r"C:\sqview\MP3\Singing Calls\XX 101 - Blue Hills BGV.mp3",
               r"D:\Musik\Unbekannt.mp3",
               r"C:\sqview\MP3\Pattern\Fast Road.mp3"]
    counts = Counter(r.title for r in SONGS.values())
    lines, missing, dupes = sp.convert_m3u(entries, PATHS, SONGS, counts)
    assert [(l.play_mode, l.name) for l in lines] == [("P", "Fast Road"),
                                                      ("S", "Blue Hills")]
    assert missing == [r"D:\Musik\Unbekannt.mp3"]
    assert dupes == 2


def test_play_mode_like_cc_insert():
    ps = SongRef("PS", "x.mp3", True, True)
    assert sp.play_mode(ps) == "S"                      # PS ohne Loop
    assert sp.play_mode(SongRef("PS", "x.mp3", True, True, 2.0, 30.0)) == "P"
    assert sp.play_mode(SongRef("P", "y.mp3", True, False)) == "P"
    assert sp.play_mode(SongRef("S", "z.mp3", False, True, 2.0, 30.0)) == "S"


def test_ambiguous_title_uses_filename():
    counts = Counter(r.title for r in SONGS.values())
    assert sp.song_line_name(SONGS[3], counts) == "Pattern/Twin A.mp3"
    assert sp.song_line_name(SONGS[2], counts) == "Fast Road"


def test_read_m3u_extm3u_bom_and_cp1252(tmp_path):
    a = tmp_path / "a.m3u"
    a.write_bytes("\ufeff#EXTM3U\r\n#EXTINF:1,x\r\nC:\\sqview\\Ä.mp3\r\n\r\n"
                  .encode("utf-8"))
    b = tmp_path / "b.M3u"
    b.write_bytes("C:\\sqview\\Plärrer.mp3\r\n".encode("cp1252"))
    assert sp.read_m3u(str(a)) == ["C:\\sqview\\Ä.mp3"]
    assert sp.read_m3u(str(b)) == ["C:\\sqview\\Plärrer.mp3"]


def _touch(path):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    open(path, "w").close()


def test_find_only_top_level_of_known_folders(tmp_path):
    root = tmp_path / "SqView"
    for rel in ["Top.M3u", "Playlist/A.m3u", "Playlists/B.m3u", "MP3/C.M3u",
                "MP3/Privat/geheim.m3u", "Anderes/D.m3u", "Playlist/x.csv",
                "sqView Databases/sqview.db"]:
        _touch(str(root / rel))
    music = str(root / "MP3")
    assert sp.sqview_root(str(root / "sqView Databases" / "sqview.db"), music) \
        == str(root)
    found = sp.find_m3u_files(str(root), [music, music])
    names = sorted(os.path.relpath(f, root).replace("\\", "/") for f in found)
    assert names == ["MP3/C.M3u", "Playlist/A.m3u", "Playlists/B.m3u", "Top.M3u"]


def test_convert_all_targets_and_write(tmp_path):
    root = tmp_path / "SqView"
    m1 = root / "Playlists" / "SC: Best.m3u"
    m1.parent.mkdir(parents=True)
    m1.write_text("C:\\sqview\\MP3\\Pattern\\Fast Road.mp3\n", encoding="utf-8")
    m2 = root / "Top.m3u"
    m2.write_text("D:\\nichts.mp3\n", encoding="utf-8")
    pls = sp.convert_all([str(m1), str(m2)], str(root), PATHS, SONGS)
    assert pls[0].target == "SqView/Playlists/SC_ Best.txt"
    assert pls[1].target == "SqView/Top.txt" and not pls[1].lines
    dest = sp.write_playlist(str(tmp_path / "playlists"), pls[0])
    assert playlist_file.read(dest)[0].name == "Fast Road"


def test_mark_song_ids_and_reader(tmp_path):
    db = tmp_path / "sqview.db"
    con = sqlite3.connect(db)
    for n in (1, 2):
        con.execute(f"CREATE TABLE markext{n} (path TEXT, row INT, playlist TEXT)")
    con.executemany("INSERT INTO markext1 VALUES (?,0,'')", [
        (r"C:\sqview\MP3\Pattern\Fast Road.mp3",),
        (r"C:\SqView\MP3\Pattern\fast road.mp3",),
        (r"D:\Musik\Weg.mp3",)])
    con.commit()
    con.close()
    reader = SqViewReader(str(db))
    marks = reader.read_marks()
    reader.close()
    assert set(marks) == {1}
    ids, missing = sp.mark_song_ids(marks, PATHS)
    assert ids == {1: [2]} and missing == 1
