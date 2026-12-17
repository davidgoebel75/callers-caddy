"""SqView-Migration: Marker -> Sprungmarken (intern#307 F3), speed nur melden.

Alle Namen frei erfunden.
"""
import sqlite3

from migration.migrate import SqViewWorker
from migration.sqview_reader import SqViewReader
from tests.migration.test_sqview_reader import SCHEMA

SRC = "C:\\SqView\\MP3\\Singing\\"


def test_parse_markers():
    assert SqViewReader.parse_markers("01:00;01:22;") == (60.0, 82.0)
    assert SqViewReader.parse_markers("00:27;00:27;00:00;") == (27.0,)
    assert SqViewReader.parse_markers(" ") == ()
    assert SqViewReader.parse_markers(None) == ()


def test_odd_speed():
    assert SqViewReader.odd_speed({'speed': 44100}) == 0
    assert SqViewReader.odd_speed({'speed': 22050}) == 0
    assert SqViewReader.odd_speed({'speed': None}) == 0
    assert SqViewReader.odd_speed({'speed': 46405}) == 46405


def test_worker_writes_jump_markers(tmp_path):
    base = tmp_path / "sqview"
    (base / "db").mkdir(parents=True)
    music = base / "MP3"
    music.mkdir()
    for name in ("XX 101 - Alpha.mp3", "XX 102 - Beta.mp3"):
        (music / name).write_bytes(b"")
    db = base / "db" / "sqview.db"
    con = sqlite3.connect(db)
    con.executescript(SCHEMA)
    con.execute("INSERT INTO music (path, volume, speed, markers) "
                "VALUES (?, 100, 44100, '01:00;01:22;')",
                (SRC + "XX 101 - Alpha.mp3",))
    con.execute("INSERT INTO music (path, volume, speed, markers) "
                "VALUES (?, 100, 46405, ' ')", (SRC + "XX 102 - Beta.mp3",))
    con.commit()
    con.close()

    target = tmp_path / "target"
    target.mkdir()
    SqViewWorker(sqview_db_path=str(db), music_dir=str(music), lyrics_dir="",
                 target_dir=str(target), copy_mode=False)._do_migration()

    con = sqlite3.connect(target / "callers_caddy.db")
    props = con.execute(
        "SELECT s.title, p.key, p.value FROM song_properties p "
        "JOIN songs s ON s.id = p.song_id WHERE p.key LIKE 'marker_%' "
        "ORDER BY p.key").fetchall()
    con.close()
    assert props == [("Alpha", "marker_1_time", "60.000"),
                     ("Alpha", "marker_2_time", "82.000")]
    log = next(target.glob("migration_log_*.txt")).read_text("utf-8")
    assert "WARNING TEMPO" in log and "46405" in log
