"""SqView-Migration: Lyrics (intern#307 L1, L3, L4). Alle Namen frei erfunden."""
import os
import sqlite3

import pytest

from migration.migrate import SqViewWorker
from migration.sqview_lyrics import (LyricsScope, cuesheet_to_html,
                                     db_link_key, db_lyrics_filename,
                                     is_db_link, is_office_lock,
                                     read_db_cuesheets)
from tests.migration.test_sqview_reader import SCHEMA

CUESHEET = (
    "<br>[header]OPENER </FONT><P><BR><BR>Heads square thru<BR>"
    "[lyrics]Sing a song[¤]s line<BR>second line</SPAN> (Circle left)<BR>"
    "</FONT><br>[header]FIGURE</FONT><P><BR>Swing and promenade<BR>"
    "<FONT COLOR=red>leftover</BODY></HTML>")


# --- Modul ------------------------------------------------------------------

def test_office_lock_and_db_link_detection():
    assert is_office_lock("C:\\Text\\~$Song.docx")
    assert not is_office_lock("C:\\Text\\Song~$.docx")
    assert is_db_link("[db]XX 0101") and is_db_link(" [DB]XX 1")
    assert not is_db_link("C:\\Text\\XX 0101.html")
    assert db_link_key("[db]XX 0101") == db_link_key("[db]xx 101")


def test_cuesheet_to_html_converts_markers():
    out = cuesheet_to_html(CUESHEET, "Alpha & Co", "XX 0101", "Some Caller")
    assert '<P CLASS="hdr">OPENER</P>' in out
    assert '<P CLASS="hdr">FIGURE</P>' in out
    assert ('<FONT CLASS="lyrics"><L>Sing a song\'s line<BR>second line'
            '</L></FONT>') in out
    assert '<FONT CLASS="title">Alpha &amp; Co</FONT>' in out
    assert "(XX 0101)" in out and "Some Caller" in out
    assert "cuesheet2.css" in out
    # Reste der SqView-Formatierung sind entfernt
    assert "[header]" not in out and "[lyrics]" not in out
    assert "COLOR=red" not in out and "</SPAN>" not in out
    assert out.count("<FONT") == out.count("</FONT>")


def test_cuesheet_to_html_header_ending_with_br():
    out = cuesheet_to_html("[header]TAG<br><br>[lyrics]End line</SPAN>",
                           "T", "XX 1")
    assert '<P CLASS="hdr">TAG</P><br>' in out
    assert "[header]" not in out


def test_cuesheet_to_html_lyrics_without_span_and_stray_nobr():
    out = cuesheet_to_html("<NOBR>[lyrics]Open line<br>Call</NOBR></NOBR>",
                           "T", "XX 1")
    assert '<FONT CLASS="lyrics"><L>Open line</L></FONT><br>Call' in out
    assert out.count("<NOBR>") == out.count("</NOBR>")


def test_cuesheet_to_html_open_lyrics_line_does_not_swallow_next():
    out = cuesheet_to_html(
        "[lyrics]First open<br>Call<br>[header]TAG</FONT><P>"
        "[lyrics]Closed one</SPAN>", "T", "XX 1")
    assert '<FONT CLASS="lyrics"><L>First open</L></FONT><br>Call' in out
    assert '<P CLASS="hdr">TAG</P><FONT CLASS="lyrics"><L>Closed one' in out
    assert "[lyrics]" not in out and "\x00" not in out


def test_db_lyrics_filename_is_windows_safe():
    assert db_lyrics_filename("XX 0101", "Who? Me/You") == \
        "XX 0101 - Who_ Me_You.html"
    assert db_lyrics_filename("", "") == "lyrics.html"


def test_read_db_cuesheets(tmp_path):
    db = tmp_path / "utility.db"
    con = sqlite3.connect(db)
    con.execute("CREATE TABLE cuesheet(label varchar(20), cuesheet varchar(1000))")
    # SqView speichert TEXT mit CP1252-Bytes ([¤] = 0xA4)
    con.execute("INSERT INTO cuesheet VALUES ('XX 0101', CAST(? AS TEXT))",
                (CUESHEET.encode("cp1252"),))
    con.commit()
    con.close()
    result = read_db_cuesheets(str(db))
    assert result[db_link_key("[db]XX 101")] == ("XX 0101", CUESHEET)
    assert read_db_cuesheets(str(tmp_path / "missing.db")) == {}


# --- Worker -----------------------------------------------------------------

SRC = "C:\\SqView\\MP3\\Singing\\"


@pytest.fixture
def sqview_setup(tmp_path):
    """SqView-Ordner mit vier Songs und einem Lyrics-Ordner."""
    base = tmp_path / "sqview"
    (base / "db").mkdir(parents=True)
    music = base / "MP3"
    music.mkdir()
    for name in ("XX 101 - Alpha.mp3", "XX 102 - Beta.mp3",
                 "Gamma Song.mp3", "Delta.mp3"):
        (music / name).write_bytes(b"")
    text = base / "Text"
    text.mkdir()
    for name in ("Gamma Song.html", "Delta Text.html", "Unused.html",
                 "cuesheet2.css", "~$Lock.docx"):
        (text / name).write_text("x", encoding="utf-8")

    con = sqlite3.connect(base / "db" / "sqview.db")
    con.executescript(SCHEMA)
    for name in ("XX 101 - Alpha.mp3", "XX 102 - Beta.mp3",
                 "Gamma Song.mp3", "Delta.mp3"):
        con.execute("INSERT INTO music (path, volume) VALUES (?, 100)",
                    (SRC + name,))
    con.executemany("INSERT INTO marry VALUES (?, ?)", [
        (SRC + "XX 101 - Alpha.mp3", "[db]XX 0101"),          # L1
        (SRC + "XX 102 - Beta.mp3", "C:\\gone\\~$Beta.docx"),  # L4
        (SRC + "Delta.mp3", "C:\\gone\\Delta Text.html"),      # im Lyrics-Ordner
    ])
    con.commit()
    con.close()

    con = sqlite3.connect(base / "db" / "utility.db")
    con.execute("CREATE TABLE cuesheet(label varchar(20), cuesheet varchar(1000))")
    con.execute("INSERT INTO cuesheet VALUES ('XX 0101', ?)", (CUESHEET,))
    con.commit()
    con.close()
    return base, tmp_path / "target"


def _migrate(base, target, scope):
    target.mkdir()
    worker = SqViewWorker(
        sqview_db_path=str(base / "db" / "sqview.db"),
        music_dir=str(base / "MP3"), lyrics_dir=str(base / "Text"),
        target_dir=str(target), copy_mode=False, lyrics_scope=scope)
    worker._do_migration()
    con = sqlite3.connect(target / "callers_caddy.db")
    rows = dict(con.execute("SELECT title, lyrics_file FROM songs"))
    con.close()
    return rows, sorted(os.listdir(target / "lyrics"))


def test_worker_matched_copies_only_used_lyrics(sqview_setup):
    rows, files = _migrate(*sqview_setup, LyricsScope.MATCHED)
    assert rows["Alpha"] == "XX 0101 - Alpha.html"
    assert rows["Beta"] == ""
    assert rows["Gamma Song"] == "Gamma Song.html"
    assert rows["Delta"] == "Delta Text.html"
    assert files == ["Delta Text.html", "Gamma Song.html",
                     "XX 0101 - Alpha.html", "cuesheet2.css"]
    target = sqview_setup[1]
    html = (target / "lyrics" / "XX 0101 - Alpha.html").read_text("utf-8")
    assert '<P CLASS="hdr">OPENER</P>' in html


def test_worker_linked_skips_name_matches(sqview_setup):
    rows, files = _migrate(*sqview_setup, LyricsScope.LINKED)
    assert rows["Gamma Song"] == ""
    assert "Gamma Song.html" not in files
    assert rows["Alpha"] == "XX 0101 - Alpha.html"


def test_worker_all_copies_library_without_lock_files(sqview_setup):
    _, files = _migrate(*sqview_setup, LyricsScope.ALL)
    assert "Unused.html" in files
    assert not any(f.startswith("~$") for f in files)
