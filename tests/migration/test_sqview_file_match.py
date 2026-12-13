"""SqView-Migration: Titel zerlegen und umbenannte Dateien wiederfinden
(intern#307 W7, S5). Alle Namen frei erfunden."""
import sqlite3

from migration.sqview_file_match import (AudioFileIndex, label_key,
                                         parse_song_name, read_record_catalog)


def _touch(root, rel):
    p = root.joinpath(*rel.split("/"))
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_bytes(b"")
    return str(p)


def test_parse_song_name_splits_label_and_title():
    p = parse_song_name("C:\\SqView\\MP3\\SIR 0350 - Sunny Hill.mp3")
    assert (p.title, p.label_full) == ("Sunny Hill", "SIR 0350")
    p = parse_song_name("Some Band - Some Tune.mp3")
    assert p.title == "Some Band - Some Tune" and p.label_full == ""
    assert parse_song_name("Don[¤]t Stop.mp3").title == "Don't Stop"


def test_parse_song_name_keeps_unknown_dash_label_together():
    p = parse_song_name("Hot Tune - Q-Bar-Q 602.MP3")
    assert (p.title, p.label_name, p.number) == ("Hot Tune", "Q-Bar-Q", "602")


def test_label_key_ignores_leading_zeros_and_case():
    assert label_key("SIR", "0350") == label_key("sir", "350")
    assert label_key("SIR", "") is None


def test_fuzzy_finds_label_with_other_number_padding(tmp_path):
    f = _touch(tmp_path, "Singing/ESP 0709 - Big Boom.mp3")
    idx = AudioFileIndex.build(str(tmp_path))
    assert idx.direct_candidates("ESP 709 - Big Boom.mp3") == []
    assert idx.find_fuzzy("ESP 709 - Big Boom.mp3") == (f, "label")


def test_fuzzy_finds_spelling_and_prefix_variants(tmp_path):
    a = _touch(tmp_path, "Party/Only Moment.mp3")
    b = _touch(tmp_path, "Party/Happy Folks.mp3")
    idx = AudioFileIndex.build(str(tmp_path))
    assert idx.find_fuzzy("OnlyMoment.mp3") == (a, "spelling")
    assert idx.find_fuzzy("07 - Happy Folks.mp3") == (b, "prefix")


def test_vocal_never_maps_to_instrumental(tmp_path):
    _touch(tmp_path, "Singing/BVR 101 - Blue Sky.mp3")
    idx = AudioFileIndex.build(str(tmp_path))
    assert idx.find_fuzzy("BVR 101 - Blue Sky (Vocal).mp3") == ("", "")


def test_plural_vocals_never_maps_to_instrumental(tmp_path):
    # Echtdaten-Fall: Eintrag "(Leads and Fills)" bekam ueber Label+Nummer
    # die Datei "(Vocals)", weil nur der Singular als Vocal galt.
    _touch(tmp_path, "S/Grey Lane (Vocals) - XYZ 208.mp3")
    idx = AudioFileIndex.build(str(tmp_path))
    assert idx.find_fuzzy("Grey Lane (Leads and Fills) - XYZ 208.mp3") == ("", "")


def test_claimed_file_is_not_given_twice(tmp_path):
    f = _touch(tmp_path, "Party/Only Moment.mp3")
    idx = AudioFileIndex.build(str(tmp_path))
    idx.claim(f)                       # gehoert schon einem anderen Song
    assert idx.find_fuzzy("OnlyMoment.mp3") == ("", "")
    idx2 = AudioFileIndex.build(str(tmp_path))
    assert idx2.find_fuzzy("OnlyMoment.mp3")[0] == f
    assert idx2.find_fuzzy("Only-Moment.mp3") == ("", "")   # schon vergeben


def test_ambiguous_fuzzy_match_is_rejected(tmp_path):
    _touch(tmp_path, "A/Only Moment.mp3")
    _touch(tmp_path, "B/Only-Moment.mp3")
    idx = AudioFileIndex.build(str(tmp_path))
    assert idx.find_fuzzy("OnlyMoment.mp3") == ("", "")


def test_record_catalog(tmp_path):
    db = tmp_path / "utility.db"
    con = sqlite3.connect(db)
    con.execute("CREATE TABLE sqrecord(label varchar(20), title varchar(60),"
                " caller varchar(50), company varchar(30),"
                " labeltitle varchar(100), cuesheet varchar(20))")
    con.execute("INSERT INTO sqrecord VALUES ('SIR 350', 'Sunny Hill',"
                " 'Pat Example', 'Sir Records', '', '[yes]')")
    con.commit()
    con.close()
    cat = read_record_catalog(str(db))
    assert cat[label_key("SIR", "0350")]["caller"] == "Pat Example"
    assert read_record_catalog(str(tmp_path / "missing.db")) == {}


def test_called_demo_and_v_suffix_count_as_vocal(tmp_path):
    _touch(tmp_path, "S/ER 1079 - Big Tune (Called by Pat Example).mp3")
    _touch(tmp_path, "S/GMP-503V-Small Tune.mp3")
    _touch(tmp_path, "S/AMR 208 - Far Tune (Demo).mp3")
    idx = AudioFileIndex.build(str(tmp_path))
    assert idx.find_fuzzy("ER 1079 - Big Tune (Instrumental).mp3") == ("", "")
    assert idx.find_fuzzy("GMP 503 - Small Tune.mp3") == ("", "")
    assert idx.find_fuzzy("AMR 208 - Far Tune.mp3") == ("", "")


def test_label_match_needs_similar_title(tmp_path):
    _touch(tmp_path, "S/SIR 0400 - Completely Other Song.mp3")
    f = _touch(tmp_path, "S/RB 3015 - Windy Road.mp3")
    idx = AudioFileIndex.build(str(tmp_path))
    assert idx.find_fuzzy("SIR 400 - Sunny Hill.mp3") == ("", "")
    assert idx.find_fuzzy("RB 3015 - 1 Windy Road.mp3") == (f, "label")
