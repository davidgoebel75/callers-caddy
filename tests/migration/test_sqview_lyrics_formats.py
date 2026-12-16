"""SqView-Migration: Lyrics-Fremdformate (intern#307 L2). Namen frei erfunden.

.mht/.docx/.pdf werden nach HTML gewandelt, .doc wird unveraendert kopiert.
"""
import os
import sqlite3
import zipfile

from migration.migrate import SqViewWorker
from migration.sqview_lyrics import LyricsScope
from tests.migration.test_sqview_reader import SCHEMA

SRC = "C:\\SqView\\MP3\\Singing\\"
W = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"


def _setup(tmp_path):
    base = tmp_path / "sqview"
    (base / "db").mkdir(parents=True)
    music = base / "MP3"
    music.mkdir()
    text = base / "Text"
    text.mkdir()
    songs = {
        "XX 201 - Web.mp3": "XX 201 - Web.mht",
        "XX 202 - Word.mp3": "XX 202 - Word.docx",
        "XX 203 - Old.mp3": "XX 203 - Old.doc",
        "XX 204 - Twin.mp3": "XX 204 - Twin.mht",   # daneben echte .html
        "XX 205 - Broken.mp3": "XX 205 - Broken.docx",
    }
    for mp3 in songs:
        (music / mp3).write_bytes(b"")
    (text / "XX 201 - Web.mht").write_bytes(
        b'MIME-Version: 1.0\r\nContent-Type: multipart/related; boundary="B"\r\n\r\n'
        b'--B\r\nContent-Type: text/html; charset="windows-1252"\r\n'
        b'Content-Transfer-Encoding: quoted-printable\r\n\r\n'
        b'<html><body>Swing and promenade</body></html>\r\n--B--\r\n')
    (text / "XX 204 - Twin.mht").write_bytes(
        (text / "XX 201 - Web.mht").read_bytes())
    (text / "XX 204 - Twin.html").write_text("echt", encoding="utf-8")
    with zipfile.ZipFile(text / "XX 202 - Word.docx", "w") as zf:
        zf.writestr("word/document.xml",
                    f'<w:document xmlns:w="{W}"><w:body><w:p><w:r>'
                    '<w:t>Heads square thru</w:t></w:r></w:p></w:body></w:document>')
    (text / "XX 203 - Old.doc").write_bytes(b"\xd0\xcf\x11\xe0alt")
    (text / "XX 205 - Broken.docx").write_bytes(b"kein zip")

    con = sqlite3.connect(base / "db" / "sqview.db")
    con.executescript(SCHEMA)
    for mp3, lyr in songs.items():
        con.execute("INSERT INTO music (path, volume) VALUES (?, 100)",
                    (SRC + mp3,))
        con.execute("INSERT INTO marry VALUES (?, ?)",
                    (SRC + mp3, "C:\\SqView\\Text\\" + lyr))
    con.commit()
    con.close()
    return base, tmp_path / "target"


def test_foreign_formats_become_html(tmp_path):
    base, target = _setup(tmp_path)
    target.mkdir()
    worker = SqViewWorker(
        sqview_db_path=str(base / "db" / "sqview.db"),
        music_dir=str(base / "MP3"), lyrics_dir=str(base / "Text"),
        target_dir=str(target), copy_mode=False,
        lyrics_scope=LyricsScope.LINKED)
    worker._do_migration()
    con = sqlite3.connect(target / "callers_caddy.db")
    rows = dict(con.execute("SELECT title, lyrics_file FROM songs"))
    con.close()
    lyr = target / "lyrics"

    assert rows["Web"] == "XX 201 - Web.html"
    assert "Swing and promenade" in (lyr / rows["Web"]).read_text("utf-8")
    assert rows["Word"] == "XX 202 - Word.html"
    assert "Heads square thru" in (lyr / rows["Word"]).read_text("utf-8")
    # .doc bleibt wie es ist
    assert rows["Old"] == "XX 203 - Old.doc"
    # Name der echten HTML-Datei im SqView-Ordner bleibt frei
    assert rows["Twin"] == "XX 204 - Twin (mht).html"
    # Nicht wandelbar -> Original kopiert
    assert rows["Broken"] == "XX 205 - Broken.docx"
    assert sorted(os.listdir(lyr)) == [
        "XX 201 - Web.html", "XX 202 - Word.html", "XX 203 - Old.doc",
        "XX 204 - Twin (mht).html", "XX 205 - Broken.docx"]
