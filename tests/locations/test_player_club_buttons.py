"""Geteilter Tanzprogramm-Button im Player (intern#309), mit echter Sandbox-DB.

Zwei Lokationen teilen die History (Club-Verbund). Der Player zeigt in einer eigenen
Zeile je Lokation einen Button; ein Klick auf den anderen Teil wechselt die Lokation ueber
die Sitzung, ein Klick auf den aktiven Teil oeffnet den Programm-Picker.
"""
import pytest

from current_session import CurrentSession
from song_db import SongDatabase

BASIC1, MS = 15, 1


class _Engine:
    def set_tempo(self, factor):
        pass


@pytest.fixture
def setup(tmp_path, keep):
    from player_widget import PlayerWidget
    db = keep(SongDatabase(str(tmp_path / "club.db")))
    session = keep(CurrentSession())
    main_loc = db.insert_location("Club Mainstream")
    class_loc = db.insert_location("Club Class")
    solo = db.insert_location("Anderer Club")
    db.set_location_program_ids(main_loc.id, [MS])
    db.set_location_program_ids(class_loc.id, [BASIC1])
    db.set_location_program_ids(solo.id, [MS])
    db.set_shared_history(class_loc.id, main_loc.id)

    # wie main._on_location_changed: Programme der Lokation in die Sitzung
    def _feed(loc):
        ids = db.get_location_program_ids(loc.id) if loc else []
        if ids:
            session.set_program_ids(ids)
    player = keep(PlayerWidget(engine=_Engine(), paths=None, session=session))
    player._db = db
    session.location_changed.connect(_feed)
    by_name = {l.name: l for l in db.get_all_locations()}
    return player, session, by_name


def test_verbund_teilt_den_button(setup):
    player, session, locs = setup
    session.set_location(locs["Club Mainstream"])
    labels = [b.text() for b in player._club_buttons]
    assert labels == ["BASIC1", "MS"]          # nach Name sortiert: Class, Mainstream
    assert [b.isChecked() for b in player._club_buttons] == [False, True]
    assert not player._club_row.isHidden()     # eigene Zeile unter dem Info-Streifen
    assert player.btn_program.text() == "MS"   # normaler Button bleibt oben


def test_klick_auf_anderen_teil_wechselt_lokation(setup):
    player, session, locs = setup
    session.set_location(locs["Club Mainstream"])
    player._club_buttons[0].click()
    assert session.location.name == "Club Class"
    assert session.program_ids == [BASIC1]
    assert [b.isChecked() for b in player._club_buttons] == [True, False]
    assert player.btn_program.text() == "BASIC1"


def test_klick_auf_aktiven_teil_oeffnet_picker(setup):
    player, session, locs = setup
    session.set_location(locs["Club Mainstream"])
    calls = []
    player.on_pick_programs = lambda: calls.append(1)
    player._club_buttons[1].click()
    assert calls == [1]
    assert session.location.name == "Club Mainstream"
    assert player._club_buttons[1].isChecked()


def test_einzellokation_behaelt_normalen_button(setup):
    player, session, locs = setup
    session.set_location(locs["Anderer Club"])
    assert player._club_buttons == []
    assert player._club_row.isHidden()
    assert player.btn_program.text() == "MS"
