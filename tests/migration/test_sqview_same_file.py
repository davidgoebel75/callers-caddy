"""intern#307: mehrere SqView-Eintraege auf derselben Audiodatei."""

import os

from migration.sqview_file_match import AudioFileIndex
from migration.sqview_reader import SqViewReader
from migration.sqview_variants import assign_audio, merge_same_file


def _song(fullpath, **settings):
    raw = dict(SqViewReader._SETTING_DEFAULTS)
    raw.update(loop_in=0.0, loop_out=0.0, title_mark="", label_check=False)
    raw.update(settings)
    raw.update(filename=fullpath.split("\\")[-1], fullpath=fullpath)
    return raw


def _index(tmp_path, files):
    for f in files:
        p = tmp_path / f
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_bytes(b"")
    return AudioFileIndex.build(str(tmp_path))


def test_old_and_new_path_merge_into_one_song(tmp_path):
    idx = _index(tmp_path, ["Afterparty/In the Ghetto.mp3"])
    old = _song("C:\\sqview\\MP3\\Afterparty\\In the Ghetto.mp3", quality=5)
    new = _song("D:\\MP3\\Afterparty\\In the Ghetto.mp3", loop_in=20.0,
                loop_out=180.0, title_mark="1")
    songs = [old, new]
    assign_audio(songs, idx)
    songs, pairs = merge_same_file(songs)
    assert songs == [old]
    assert pairs == [(old, new)]
    # Leere Einstellungen kommen aus dem zweiten Eintrag, gesetzte bleiben
    assert old["quality"] == 5
    assert (old["loop_in"], old["loop_out"]) == (20.0, 180.0)
    assert old["title_mark"] == "1"
    # Historie des zweiten Eintrags haengt ueber den Alias am Song
    assert new in old["_aliases"]


def test_set_values_of_first_entry_win(tmp_path):
    idx = _index(tmp_path, ["Pattern/Joe.mp3"])
    a = _song("C:\\sqview\\MP3\\Pattern\\Joe.mp3", tempo=0.97)
    b = _song("D:\\MP3\\Pattern\\Joe.mp3", tempo=1.05)
    songs = [a, b]
    assign_audio(songs, idx)
    songs, _pairs = merge_same_file(songs)
    assert songs == [a] and a["tempo"] == 0.97


def test_renamed_file_found_in_own_folder(tmp_path):
    """GrandMarch\\13 - X heisst jetzt GrandMarch\\03 - X; der direkte
    Treffer Pattern\\13 - X gehoert dem Pattern-Eintrag."""
    idx = _index(tmp_path, ["Pattern/13 - Martin Kromer.mp3",
                            "GrandMarch/03 - Martin Kromer.mp3"])
    pat = _song("C:\\SqView\\MP3\\Pattern\\13 - Martin Kromer.mp3")
    gm = _song("C:\\SqView\\MP3\\GrandMarch\\13 - Martin Kromer.mp3")
    songs = [pat, gm]
    assign_audio(songs, idx)
    assert os.path.basename(os.path.dirname(pat["_src"])) == "Pattern"
    assert os.path.basename(os.path.dirname(gm["_src"])) == "GrandMarch"
    assert gm["_how"]
    songs, pairs = merge_same_file(songs)
    assert len(songs) == 2 and not pairs


def test_without_free_file_in_own_folder_entries_merge(tmp_path):
    idx = _index(tmp_path, ["Afterparty/Happy Together.mp3"])
    a = _song("C:\\sqview\\MP3\\Afterparty\\Happy Together.mp3")
    b = _song("D:\\Musik\\Hits der 60er\\Happy Together.mp3")
    songs = [a, b]
    assign_audio(songs, idx)
    songs, pairs = merge_same_file(songs)
    assert songs == [a] and pairs == [(a, b)]


def test_entries_without_file_stay_separate(tmp_path):
    idx = _index(tmp_path, [])
    a = _song("C:\\sqview\\MP3\\X\\Gone.mp3")
    b = _song("D:\\MP3\\X\\Gone.mp3")
    songs = [a, b]
    assign_audio(songs, idx)
    songs, pairs = merge_same_file(songs)
    assert len(songs) == 2 and not pairs


def test_entry_from_other_folder_does_not_steal_renamed_file(tmp_path):
    """Chris: die Datei liegt im Hauptordner, beide Eintraege (Pattern und
    GrandMarch) weichen ab. Pattern darf GrandMarch\\03 nicht reservieren."""
    idx = _index(tmp_path, ["13 - Martin Kromer.mp3",
                            "GrandMarch/03 - Martin Kromer.mp3"])
    pat = _song("C:\\SqView\\MP3\\Pattern\\13 - Martin Kromer.mp3")
    gm = _song("C:\\SqView\\MP3\\GrandMarch\\13 - Martin Kromer.mp3")
    songs = [pat, gm]
    assign_audio(songs, idx)
    assert os.path.basename(pat["_src"]) == "13 - Martin Kromer.mp3"
    assert os.path.basename(gm["_src"]) == "03 - Martin Kromer.mp3"
