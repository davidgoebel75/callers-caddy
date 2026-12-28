"""Geteilte Historie ueber mehrere Schritte (intern#311).

Teilt A mit B und danach B mit C, muessen alle drei dieselbe Historie sehen.
Frueher zeigte A weiter auf B: A verlor die Historie, und neue Plays an A
landeten unter B, wo sie keine der drei Lokationen mit C gemeinsam hatte.
"""
import pytest

from caddy.locations.shared_history import chained_links
from song_db import Song, SongDatabase


@pytest.fixture
def db(tmp_path, keep):
    return keep(SongDatabase(str(tmp_path / "shared.db")))


def _locations(db, names):
    return [db.insert_location(n).id for n in names]


def _songs(db, count):
    return [db.insert(Song(filename=f"{i}.mp3", title=str(i))).id
            for i in range(count)]


def _group(db, location_id):
    return {row[0] for row in db.get_history_group(location_id)[1]}


def _links(db):
    return {loc.id: loc.shared_history_with for loc in db.get_all_locations()}


def _old_link(db, location_id, target_id):
    """Verweis so setzen, wie ihn Versionen bis 2.2.2 hinterlassen haben."""
    db._conn.execute("UPDATE locations SET shared_history_with=? WHERE id=?",
                     (target_id, location_id))
    db._conn.commit()


def _old_play(db, song_id, location_id):
    db._conn.execute("INSERT INTO play_history (song_id, location_id) VALUES (?, ?)",
                     (song_id, location_id))
    db._conn.commit()


def _reopen(db, keep):
    db.close()
    return keep(SongDatabase(db.db_path))


def test_chain_keeps_group_and_history_together(db):
    a, b, c = _locations(db, "ABC")
    before, after = _songs(db, 2)
    db.log_play(before, a)
    db.set_shared_history(a, b)
    db.set_shared_history(b, c)
    db.log_play(after, a)

    for loc in (a, b, c):
        assert _group(db, loc) == {a, b, c}
        assert set(db.get_last_played_map(loc)) == {before, after}


def test_closing_a_chain_to_a_ring_keeps_one_target(db):
    a, b, c = _locations(db, "ABC")
    db.set_shared_history(a, b)
    db.set_shared_history(b, c)
    db.set_shared_history(c, a)     # A fuehrt schon zu C: nichts zu tun
    assert _links(db) == {a: c, b: c, c: None}


def test_unsharing_the_middle_leaves_the_others_together(db):
    a, b, c = _locations(db, "ABC")
    db.set_shared_history(a, b)
    db.set_shared_history(b, c)
    db.set_shared_history(b, None)
    assert _group(db, a) == _group(db, c) == {a, c}
    assert _group(db, b) == {b}


def test_sharing_works_after_a_location_was_deleted(db):
    """Verwaiste Historie einer geloeschten Lokation stoppte das Teilen."""
    gone, a, b = _locations(db, ["Weg", "A", "B"])
    song, = _songs(db, 1)
    db.log_play(song, gone)
    db.log_play(song, a)
    db.delete_location(gone, delete_history=False)

    assert db.set_shared_history(a, b) == 1
    assert set(db.get_last_played_map(a)) == {song}
    # Das Protokoll der geloeschten Lokation bleibt stehen
    assert db.count_history_entries(gone) == 1


def test_start_repairs_an_existing_chain(db, keep):
    a, b, c, solo = _locations(db, "ABCD")
    at_c, at_b, at_solo = _songs(db, 3)
    _old_link(db, a, b)
    _old_link(db, b, c)
    _old_play(db, at_c, c)
    _old_play(db, at_b, b)          # an A gespielt, unter B protokolliert
    _old_play(db, at_solo, solo)

    db = _reopen(db, keep)
    assert _links(db) == {a: c, b: c, c: None, solo: None}
    for loc in (a, b, c):
        assert set(db.get_last_played_map(loc)) == {at_c, at_b}
    assert set(db.get_last_played_map(solo)) == {at_solo}


def test_start_repairs_an_existing_ring(db, keep):
    a, b, c = _locations(db, "ABC")
    at_b, at_c = _songs(db, 2)
    _old_link(db, a, b)
    _old_link(db, b, c)
    _old_link(db, c, b)
    _old_play(db, at_b, b)
    _old_play(db, at_c, c)

    db = _reopen(db, keep)
    assert _links(db) == {a: b, b: None, c: b}
    for loc in (a, b, c):
        assert set(db.get_last_played_map(loc)) == {at_b, at_c}


def _delete_song_keep_history(db, song_id):
    SongDatabase.bulk_delete_on_connection(db._conn, [song_id], delete_history=False)


def _old_start(db):
    """Als waere die DB noch nie mit der Heilung geoeffnet worden."""
    db._conn.execute("DELETE FROM app_meta WHERE key='stats_cache_rebuilt'")
    db._conn.commit()


def test_sharing_works_after_a_song_was_deleted(db):
    a, b = _locations(db, "AB")
    gone, song = _songs(db, 2)
    db.log_play(gone, a)
    db.log_play(song, a)
    _delete_song_keep_history(db, gone)

    assert db.set_shared_history(a, b) == 2
    assert set(db.get_last_played_map(a)) == {song}


def test_start_repairs_a_chain_with_history_of_a_deleted_song(db, keep):
    """Behaltene Historie eines geloeschten Songs brach den Start ab."""
    a, b, c = _locations(db, "ABC")
    song, gone = _songs(db, 2)
    _old_link(db, a, b)
    _old_link(db, b, c)
    _old_play(db, song, b)
    _old_play(db, gone, c)
    _delete_song_keep_history(db, gone)

    db = _reopen(db, keep)
    assert _links(db) == {a: c, b: c, c: None}
    for loc in (a, b, c):
        assert set(db.get_last_played_map(loc)) == {song}
    assert db.count_history_entries(c) == 2     # Protokoll bleibt vollstaendig


def test_failed_repair_changes_nothing_and_is_retried(db, keep, monkeypatch):
    a, b, c = _locations(db, "ABC")
    song, = _songs(db, 1)
    db.log_play(song, b)
    _old_link(db, a, b)
    _old_link(db, b, c)
    real = SongDatabase._fill_stats_cache

    def broken(self):
        real(self)
        raise RuntimeError("Test")
    with monkeypatch.context() as m:
        m.setattr(SongDatabase, "_fill_stats_cache", broken)
        db = _reopen(db, keep)
        assert not db._conn.in_transaction
        assert _links(db) == {a: b, b: c, c: None}
        assert db.count_history_entries(b) == 1
        assert db._conn.execute(
            "SELECT COUNT(*) FROM song_location_stats").fetchone() == (1,)

    db = _reopen(db, keep)
    assert _links(db) == {a: c, b: c, c: None}
    assert set(db.get_last_played_map(a)) == {song}


def test_repair_leaves_groups_without_a_chain_alone(db, keep):
    a, b, c, member, leader = _locations(db, "ABCDE")
    song, = _songs(db, 1)
    _old_link(db, a, b)
    _old_link(db, b, c)
    _old_link(db, member, leader)
    _old_play(db, song, member)

    db = _reopen(db, keep)
    assert _links(db)[a] == c
    assert db.count_history_entries(member) == 1


def test_start_refills_an_emptied_cache_once(db, keep, monkeypatch):
    """Bis 2.2.2 konnte ein gescheitertes Teilen den Cache leer hinterlassen."""
    a, = _locations(db, "A")
    song, = _songs(db, 1)
    db.log_play(song, a)
    db._conn.execute("DELETE FROM song_location_stats")
    _old_start(db)

    db = _reopen(db, keep)
    assert set(db.get_last_played_map(a)) == {song}

    monkeypatch.setattr(SongDatabase, "_fill_stats_cache",
                        lambda self: pytest.fail("zweiter Neuaufbau"))
    _reopen(db, keep)


@pytest.mark.parametrize("links, expected", [
    ({}, {}),
    ({1: 2, 3: 2}, {}),                         # alles schon direkt
    ({1: 2, 2: 3}, {1: 3}),
    ({1: 2, 2: 3, 3: 4}, {1: 4, 2: 4}),
    ({1: 1}, {1: None}),                        # Verweis auf sich selbst
    ({2: 3, 3: 2}, {2: None}),                  # Ring: kleinste ID fuehrt
    ({1: 3, 2: 3, 3: 2}, {1: 2, 2: None}),
])
def test_chained_links(links, expected):
    assert chained_links(links) == expected
