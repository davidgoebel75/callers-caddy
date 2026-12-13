"""intern#307 S3: alle Audiodateien der Musikordner und Varianten."""

import sqlite3

import pytest

from migration.migrate import SqViewWorker
from migration.sqview_variants import (CLEAR, ENTRY, OPEN, AudioScope,
                                       apply_variants, group_variants,
                                       map_music_dirs, scan_groups,
                                       song_from_file)
from tests.migration.test_sqview_reader import SCHEMA

SRC = "C:\\sqview\\MP3\\"


def _touch(path):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(b"")


@pytest.fixture
def setup(tmp_path):
    """SqView mit Musikordnern Pattern/Singing und einem privaten Ordner."""
    base = tmp_path / "sqview"
    music = base / "MP3"
    files = [
        # Gruppe CLEAR: Hauptdatei ohne Zusatz (ohne Eintrag), Variante mit
        "Singing/A 1018 - Beautiful Woman.mp3",
        "Singing/A 1018 - Beautiful Woman (High Key).mp3",
        # Gruppe ENTRY: nur Varianten, eine mit SqView-Eintrag
        "Pattern/Cora - Amsterdam (mit Harmony).mp3",
        "Pattern/Cora - Amsterdam (ohne Harmony).mp3",
        # Gruppe OPEN: nur Varianten, keine mit Eintrag
        "Pattern/Lena - Satellite (mit Vocals).mp3",
        "Pattern/Lena - Satellite (ohne Vocals).mp3",
        # Einzeldatei ohne Eintrag
        "Pattern/AM Hoedown.mp3",
        # privater Ordner: kein SqView-Musikordner (F6)
        "Privat/Geheim.mp3",
    ]
    for f in files:
        _touch(music / f)
    (base / "db").mkdir(parents=True)
    con = sqlite3.connect(base / "db" / "sqview.db")
    con.executescript(SCHEMA)
    con.executemany(
        "INSERT INTO music (path, volume, loopset, loopstop, tempo)"
        " VALUES (?, 100, ?, ?, 0)", [
            (SRC + "Singing\\A 1018 - Beautiful Woman (High Key).mp3", 5.0, 90.0),
            (SRC + "Pattern\\Cora - Amsterdam (mit Harmony).mp3", 0.0, 0.0),
        ])
    con.executemany("INSERT INTO ini VALUES (?, ?)", [
        ("music - dirpath1", "C:\\sqview\\MP3\\Pattern"),
        ("music - dirpath2", "C:\\sqview\\MP3\\Singing"),
    ])
    con.commit()
    con.close()
    return base


def test_map_music_dirs_follows_chosen_folder(setup):
    dirs = map_music_dirs(["C:\\sqview\\MP3\\Pattern", "C:\\sqview\\MP3\\Singing",
                           "C:\\sqview\\MP3\\Fehlt"], str(setup / "MP3"))
    assert [d.split("\\")[-1].split("/")[-1] for d in dirs] == ["Pattern", "Singing"]


def test_map_music_dirs_when_subfolder_chosen(setup):
    dirs = map_music_dirs(["C:\\sqview\\MP3\\Pattern"],
                          str(setup / "MP3" / "Pattern"))
    assert len(dirs) == 1 and dirs[0].endswith("Pattern")


def _groups(setup, scope=AudioScope.ALL):
    return {g.title: g for g in scan_groups(
        str(setup / "db" / "sqview.db"), str(setup / "MP3"), scope)}


def test_group_status_and_suggestion(setup):
    groups = _groups(setup)
    assert set(groups) == {"A 1018 - Beautiful Woman", "Cora - Amsterdam",
                           "Lena - Satellite"}
    clear = groups["A 1018 - Beautiful Woman"]
    assert clear.status == CLEAR
    assert clear.files[clear.default_main].stem == "A 1018 - Beautiful Woman"
    entry = groups["Cora - Amsterdam"]
    assert entry.status == ENTRY
    assert entry.files[entry.default_main].stem.endswith("(mit Harmony)")
    assert groups["Lena - Satellite"].status == OPEN
    assert groups["Lena - Satellite"].default_main is None


def test_listed_scope_ignores_files_without_entry(setup):
    assert _groups(setup, AudioScope.LISTED) == {}


def test_apply_takes_settings_from_only_variant(tmp_path):
    main = song_from_file(str(tmp_path / "X 1 - Song.mp3"))
    var = song_from_file(str(tmp_path / "X 1 - Song (High Key).mp3"))
    var.update(_unlisted=False, loop_in=5.0, loop_out=90.0)
    groups = group_variants([main, var])
    songs, merged = apply_variants([main, var], groups)
    assert merged == 1 and songs == [main]
    assert main['loop_in'] == 5.0 and main['_variants'][0][0] == "High Key"


def test_apply_respects_user_choice(tmp_path):
    a = song_from_file(str(tmp_path / "Lena - Satellite (mit Vocals).mp3"))
    b = song_from_file(str(tmp_path / "Lena - Satellite (ohne Vocals).mp3"))
    groups = group_variants([a, b])
    key = groups[0].key
    songs, merged = apply_variants([a, b], groups, {key: None})
    assert merged == 0 and len(songs) == 2
    idx = [f.song for f in groups[0].files].index(b)
    songs, merged = apply_variants([a, b], groups, {key: idx})
    assert songs == [b] and b['_variants'][0][1] == a['_src']


def test_worker_imports_all_files_and_variants(setup, tmp_path):
    target = tmp_path / "cc"
    target.mkdir()
    worker = SqViewWorker(
        sqview_db_path=str(setup / "db" / "sqview.db"),
        music_dir=str(setup / "MP3"), lyrics_dir="", target_dir=str(target),
        copy_mode=False, audio_scope=AudioScope.ALL)
    worker._do_migration()
    con = sqlite3.connect(target / "callers_caddy.db")
    songs = {r[1]: r for r in con.execute(
        "SELECT id, filename, loop_in FROM songs")}
    props = con.execute("SELECT song_id, key, value FROM song_properties"
                        " WHERE key LIKE 'music_%'").fetchall()
    con.close()
    names = {f.replace("\\", "/").split("/")[-1] for f in songs}
    # Privater Ordner bleibt draussen, OPEN-Gruppe bleibt getrennt
    assert "Geheim.mp3" not in names
    assert {"AM Hoedown.mp3", "Lena - Satellite (mit Vocals).mp3",
            "Lena - Satellite (ohne Vocals).mp3"} <= names
    # CLEAR: Hauptdatei ist der Song, uebernimmt Loop der Variante
    main = next(r for f, r in songs.items()
                if f.endswith("A 1018 - Beautiful Woman.mp3"))
    assert main[2] == 5.0
    assert "A 1018 - Beautiful Woman (High Key).mp3" not in names
    assert (main[0], "music_2_name", "High Key") in props
