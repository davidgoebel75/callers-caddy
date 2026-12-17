"""SqView-Migration: Lyrics ueber den SqView-Katalog (intern#307 L5).

Alle Namen frei erfunden.
"""
import sqlite3

from migration.migrate import SqViewWorker
from migration.sqview_lyrics import (LyricsScope, match_catalog,
                                     read_cuesheet_catalog)
from tests.migration.test_sqview_reader import SCHEMA

SRC = "C:\\SqView\\MP3\\Singing\\"
TXT = "C:\\SqView\\Text\\"


def _catalog_db(path, rows):
    con = sqlite3.connect(path)
    con.executescript(SCHEMA)
    con.executemany("INSERT INTO cuesheet (label, title, path) VALUES (?, ?, ?)",
                    rows)
    con.commit()
    con.close()


def test_read_catalog_and_match(tmp_path):
    db = tmp_path / "sqview.db"
    _catalog_db(db, [
        ("XX 0103", "Epsilon", TXT + "XX 103 Epsilon Cues.html"),
        ("YY 0007", "Side A", TXT + "YY 7 A.html"),
        ("YY 0007", "Side B", TXT + "YY 7 B.html"),
    ])
    cat = read_cuesheet_catalog(str(db))
    index = {"xx 103 epsilon cues": "XX 103 Epsilon Cues.html",
             "yy 7 a": "YY 7 A.html", "yy 7 b": "YY 7 B.html"}
    # Label mit/ohne fuehrende Null, kleiner Tippfehler im Titel
    assert match_catalog("XX", "103", "Epsilom", cat, index) == \
        "XX 103 Epsilon Cues.html"
    # Anderer Song unter demselben Label (eigener Text): kein Treffer
    assert match_catalog("XX", "103", "Ganz anderer Titel", cat, index) == ""
    # Zwei Dateien zum Label: der Titel entscheidet
    assert match_catalog("YY", "7", "Side B", cat, index) == "YY 7 B.html"
    assert match_catalog("YY", "7", "Unbekannt", cat, index) == ""
    # Datei fehlt im Lyrics-Ordner, oder Label unbekannt
    assert match_catalog("XX", "103", "Epsilon", cat, {}) == ""
    assert match_catalog("ZZ", "1", "Epsilon", cat, index) == ""
    assert read_cuesheet_catalog(str(tmp_path / "missing.db")) == {}


def test_worker_uses_catalog_before_name_heuristic(tmp_path):
    base = tmp_path / "sqview"
    (base / "db").mkdir(parents=True)
    music = base / "MP3"
    music.mkdir()
    (music / "XX 103 - Epsilon.mp3").write_bytes(b"")
    text = base / "Text"
    text.mkdir()
    # Der Name allein passt nicht, der Katalog kennt die Datei
    (text / "XX 103 Epsilon Cues.html").write_text("x", encoding="utf-8")
    db = base / "db" / "sqview.db"
    _catalog_db(db, [("XX 0103", "Epsilon", TXT + "XX 103 Epsilon Cues.html")])
    con = sqlite3.connect(db)
    con.execute("INSERT INTO music (path, volume) VALUES (?, 100)",
                (SRC + "XX 103 - Epsilon.mp3",))
    con.commit()
    con.close()

    def run(scope, target):
        target.mkdir()
        SqViewWorker(sqview_db_path=str(db), music_dir=str(music),
                     lyrics_dir=str(text), target_dir=str(target),
                     copy_mode=False, lyrics_scope=scope)._do_migration()
        con = sqlite3.connect(target / "callers_caddy.db")
        rows = dict(con.execute("SELECT title, lyrics_file FROM songs"))
        con.close()
        return rows

    assert run(LyricsScope.MATCHED, tmp_path / "t1")["Epsilon"] == \
        "XX 103 Epsilon Cues.html"
    # Nur verknuepfte Lyrics: der Katalog zaehlt nicht als Verknuepfung
    assert run(LyricsScope.LINKED, tmp_path / "t2")["Epsilon"] == ""
