"""SqView-Migration: Reader gegen eine aeltere SqView-DB (intern#307).

Die Test-DB bildet das Schema einer echten Nutzer-DB nach (ohne Spalte
pitchfloat), Inhalte sind frei erfunden.
"""
import os
import sqlite3

import pytest

from migration.sqview_reader import SqViewReader

# Schema wie in SqView-Versionen ohne pitchfloat (Stand Nutzer-DB 12/2026)
SCHEMA = """
CREATE TABLE music(path varchar(100), speed int, pitch int, tempo double,
    volume int, loopset double, loopstop double, eq1 int, eq2 int, eq3 int,
    markers varchar(150), rate int, length int, comment varchar(150),
    date varchar(20), eq4 int, eq5 int, eq6 int, eq7 int, eq8 int, eq9 int,
    eq10 int, keypitch int, keytime double);
CREATE TABLE marry(path varchar(75), html varchar(75));
CREATE TABLE track(date varchar(50), time varchar(50), path varchar(75),
    name varchar(50), list varchar(10), fullpath varchar(100), level int);
CREATE TABLE markext1(path varchar(75), row int, playlist varchar(100));
CREATE TABLE cuesheet(label varchar(75), title varchar(75),
    labeltitle varchar(75), extension varchar(75), path varchar(75));
CREATE TABLE ini(name varchar(75), value varchar(75));
"""

ROOT = "C:\\SqView\\MP3"


def _music(path, pitch=0, loopset=0.0, loopstop=0.0, comment="",
           volume=100, rate=0):
    return (path, 0, pitch, 0.0, volume, loopset, loopstop, comment, rate)


@pytest.fixture
def sqview_db(tmp_path):
    db = tmp_path / "sqview.db"
    con = sqlite3.connect(db)
    con.executescript(SCHEMA)
    con.executemany(
        "INSERT INTO music (path, speed, pitch, tempo, volume, loopset,"
        " loopstop, comment, rate) VALUES (?,?,?,?,?,?,?,?,?)",
        [
            _music("dummydb"),
            _music(ROOT + "\\Patter\\Hoedown One - XX 101.mp3",
                   loopset=12.5, loopstop=98.0, comment=" gut zum Start ",
                   volume=50, rate=7),
            # gleicher Dateiname in zwei Ordnern -> zwei Songs (S1)
            _music(ROOT + "\\Patter\\Same Name - XX 200.mp3"),
            _music(ROOT + "\\March\\Same Name - XX 200.mp3", pitch=-2),
            # nicht abspielbare Formate (S2)
            _music(ROOT + "\\Singing\\Old Tune - XX 300.wma"),
            _music(ROOT + "\\Singing\\Beep.mid"),
            _music(ROOT + "\\Singing\\Waltz Time - XX 400.wav"),
        ])
    # Liste/Historie mit anderer Schreibweise der Wurzel (S4)
    con.execute("INSERT INTO markext1 VALUES (?, 1, '')",
                ("c:\\sqview\\mp3\\patter\\hoedown one - xx 101.mp3",))
    con.execute(
        "INSERT INTO track VALUES ('2026-01-05', '20:15', ?, 'Club A', '1',"
        " ?, 2)",
        ("Extra Song - XX 500.mp3",
         "C:\\sqview\\MP3\\Singing\\Extra Song - XX 500.mp3"))
    con.execute("INSERT INTO marry VALUES (?, ?)",
                ("c:\\SQVIEW\\mp3\\Patter\\Hoedown One - XX 101.mp3",
                 "C:\\SqView\\Text\\Hoedown One.html"))
    con.commit()
    con.close()
    return str(db)


def _by_path(songs):
    return {SqViewReader.path_key(s["fullpath"]): s for s in songs}


def test_read_songs_without_pitchfloat_column(sqview_db):
    """B1: Fehlt eine Spalte, bricht der Reader nicht ab."""
    reader = SqViewReader(sqview_db)
    rows = reader.read_songs()
    reader.close()
    assert len(rows) == 6
    assert all(r["pitchfloat"] is None for r in rows)
    assert rows[0]["loopstop"] == 98.0


def test_same_filename_in_two_folders_stays_two_songs(sqview_db):
    """S1: Schluessel ist der Vollpfad, nicht der Dateiname."""
    reader = SqViewReader(sqview_db)
    songs = _by_path(reader.read_all_song_paths())
    reader.close()
    patter = SqViewReader.path_key(ROOT + "\\Patter\\Same Name - XX 200.mp3")
    march = SqViewReader.path_key(ROOT + "\\March\\Same Name - XX 200.mp3")
    assert patter in songs and march in songs
    assert songs[march]["pitch"] == -2
    assert songs[patter]["pitch"] == 0


def test_unsupported_formats_are_reported_not_dropped(sqview_db):
    """S2: WAV wird uebernommen, WMA/MID landen in unsupported_paths."""
    reader = SqViewReader(sqview_db)
    songs = reader.read_all_song_paths()
    reader.close()
    names = {s["filename"] for s in songs}
    assert "Waltz Time - XX 400.wav" in names
    assert not any(n.lower().endswith((".wma", ".mid")) for n in names)
    assert sorted(os.path.splitext(p)[1] for p in reader.unsupported_paths) \
        == [".mid", ".wma"]


def test_mixed_case_paths_are_one_song(sqview_db):
    """S4: C:\\SqView und c:\\sqview meinen dieselbe Datei."""
    reader = SqViewReader(sqview_db)
    songs = reader.read_all_song_paths()
    marriages = reader.read_marriages()
    reader.close()
    hoedown = [s for s in songs if s["filename"].lower().startswith("hoedown")]
    assert len(hoedown) == 1
    # music-Eintrag gewinnt (mit Loop), nicht der Listen-Eintrag
    assert hoedown[0]["loop_out"] == 98.0
    assert marriages.get(SqViewReader.path_key(hoedown[0]["fullpath"])) \
        == "C:\\SqView\\Text\\Hoedown One.html"
    # Song nur aus der Historie kommt ebenfalls an
    assert any(s["filename"] == "Extra Song - XX 500.mp3" for s in songs)
    assert len(songs) == 5


def test_path_key_normalizes_separator_and_case():
    assert SqViewReader.path_key("C:/SqView/MP3/A.mp3") \
        == SqViewReader.path_key("c:\\sqview\\mp3\\a.MP3 ")


def test_rating_volume_comment_are_read(sqview_db):
    """W2/W3/W5: Bewertung, Lautstaerke, Kommentar kommen im Song an."""
    reader = SqViewReader(sqview_db)
    songs = reader.read_all_song_paths()
    reader.close()
    hoedown = next(s for s in songs if s["filename"].startswith("Hoedown"))
    assert hoedown["quality"] == 7
    assert hoedown["volume"] == 0.5
    assert hoedown["comment"] == "gut zum Start"
    other = next(s for s in songs if s["filename"].startswith("Waltz"))
    assert (other["quality"], other["volume"], other["comment"]) == (0, 1.0, "")


def test_duplicate_music_rows_are_merged(tmp_path):
    """Gleicher Pfad zweimal in music (andere Schreibweise): Werte ergaenzen
    sich, der erste Eintrag mit leeren Feldern verliert nichts."""
    db = tmp_path / "sqview.db"
    con = sqlite3.connect(db)
    con.executescript(SCHEMA)
    con.executemany(
        "INSERT INTO music (path, speed, pitch, tempo, volume, loopset,"
        " loopstop, comment, rate) VALUES (?,?,?,?,?,?,?,?,?)",
        [_music(ROOT + "\\S\\Twice - XX 1.mp3", pitch=2),
         _music(ROOT.lower() + "\\s\\twice - xx 1.mp3", pitch=-3,
                loopset=1.0, loopstop=20.0, comment="1983", rate=6)])
    con.commit()
    con.close()
    reader = SqViewReader(str(db))
    songs = reader.read_all_song_paths()
    reader.close()
    assert len(songs) == 1
    s = songs[0]
    assert (s["pitch"], s["quality"], s["comment"]) == (2, 6, "1983")
    assert (s["loop_in"], s["loop_out"]) == (1.0, 20.0)


def test_tempo_percent_becomes_factor(tmp_path):
    """W1: SqView speichert Tempo als % Aenderung zum Original (Hilfe S. 23),
    CC als Faktor. Leere Dublette uebernimmt das Tempo der anderen Zeile."""
    db = tmp_path / "sqview.db"
    con = sqlite3.connect(db)
    con.executescript(SCHEMA)
    con.executemany(
        "INSERT INTO music (path, tempo, volume) VALUES (?, ?, 100)",
        [(ROOT + "\\S\\Slow - XX 1.mp3", -3.0),
         (ROOT + "\\S\\Fast - XX 2.mp3", 20.0),
         (ROOT + "\\S\\Plain - XX 3.mp3", 0.0),
         (ROOT + "\\S\\Twice - XX 4.mp3", 0.0),
         (ROOT.lower() + "\\s\\twice - xx 4.mp3", 4.0)])
    con.commit()
    con.close()
    reader = SqViewReader(str(db))
    tempo = {s["filename"].split(" - ")[0]: s["tempo"]
             for s in reader.read_all_song_paths()}
    reader.close()
    assert tempo == {"Slow": 0.97, "Fast": 1.2, "Plain": 1.0, "Twice": 1.04}


def test_convert_tempo_percent_is_clamped():
    from migration.converter import Converter
    assert Converter.convert_tempo_percent(None) == 1.0
    assert Converter.convert_tempo_percent("x") == 1.0
    assert Converter.convert_tempo_percent(-80) == 0.5
    assert Converter.convert_tempo_percent(75) == 1.5
