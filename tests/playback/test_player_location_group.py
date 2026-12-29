"""Lokations-Gruppe im Player (intern#309), mit echter Sandbox-DB.

Zwei Lokationen teilen die Historie (Lokations-Gruppe). Der Player zeigt in
einer eigenen Zeile unter dem Info-Streifen je Lokation einen Button; ein Klick
auf einen anderen Button wechselt die Lokation ueber die Sitzung, ein Klick auf
den aktiven Button oeffnet den Programm-Picker. Der Tanzprogramm-Button im
Info-Streifen bleibt.
"""
import pytest

from caddy.locations.location_programs import apply_location_programs
from current_session import CurrentSession
from song_db import SongDatabase

BASIC1, MS = 15, 1


class _Engine:
    def set_tempo(self, factor):
        pass


@pytest.fixture
def setup(tmp_path, keep):
    from player_widget import PlayerWidget
    db = keep(SongDatabase(str(tmp_path / "group.db")))
    session = keep(CurrentSession())
    main_loc = db.insert_location("Club Mainstream")
    class_loc = db.insert_location("Club Class")
    solo = db.insert_location("Anderer Club")
    db.set_location_program_ids(main_loc.id, [MS])
    db.set_location_program_ids(class_loc.id, [BASIC1])
    db.set_location_program_ids(solo.id, [MS])
    db.set_shared_history(class_loc.id, main_loc.id)

    player = keep(PlayerWidget(engine=_Engine(), paths=None, session=session))
    player._db = db
    # dieselbe Funktion wie main._on_location_changed, in derselben Reihenfolge
    # (der Player haengt vor main an der Sitzung)
    session.location_changed.connect(
        lambda loc: apply_location_programs(session, db, loc))
    by_name = {loc.name: loc for loc in db.get_all_locations()}
    return player, session, db, by_name


def _labels(player):
    return [b.text() for b in player._group_buttons]


def test_gruppe_zeigt_eigene_zeile(setup):
    player, session, _db, locs = setup
    session.set_location(locs["Club Mainstream"])
    assert _labels(player) == ["BASIC1", "MS"]      # nach Name sortiert: Class, Mainstream
    assert [b.isChecked() for b in player._group_buttons] == [False, True]
    assert not player._group_row.isHidden()
    assert player.btn_program.text() == "MS"        # Tanzprogramm-Button bleibt oben


def test_klick_auf_anderen_button_wechselt_lokation(setup):
    player, session, _db, locs = setup
    session.set_location(locs["Club Mainstream"])
    player._group_buttons[0].click()
    assert session.location.name == "Club Class"
    assert session.program_ids == [BASIC1]
    assert [b.isChecked() for b in player._group_buttons] == [True, False]
    assert player.btn_program.text() == "BASIC1"


def test_klick_auf_aktiven_button_oeffnet_picker(setup):
    player, session, _db, locs = setup
    session.set_location(locs["Club Mainstream"])
    calls = []
    player.on_pick_programs = lambda: calls.append(1)
    player._group_buttons[1].click()
    assert calls == [1]
    assert session.location.name == "Club Mainstream"
    assert player._group_buttons[1].isChecked()


def test_einzellokation_hat_keine_zeile(setup):
    player, session, _db, locs = setup
    session.set_location(locs["Anderer Club"])
    assert player._group_buttons == []
    assert player._group_row.isHidden()
    assert player.btn_program.text() == "MS"


def test_wechsel_baut_die_zeile_nur_einmal(setup, monkeypatch):
    """Der Player hoert vor main auf den Wechsel. Er nimmt gleich die Programme
    der neuen Lokation, sonst baut er erst mit der alten Wahl und dann nochmal."""
    import player_widget
    player, session, _db, locs = setup
    session.set_location(locs["Club Mainstream"])
    built = []

    class _Counting(player_widget.QPushButton):
        def __init__(self, *args):
            super().__init__(*args)
            built.append(1)

    monkeypatch.setattr(player_widget, "QPushButton", _Counting)
    player._group_buttons[0].click()                 # zu Class
    assert len(built) == 2                            # ein Aufbau mit zwei Buttons
    assert _labels(player) == ["BASIC1", "MS"]


def test_geloeschte_lokation_verschwindet_beim_klick(setup):
    """Lokationsdialog loescht die Partner-Lokation und schliesst ohne OK:
    Der Klick auf ihren Button wechselt nicht, sondern raeumt die Zeile auf."""
    player, session, db, locs = setup
    session.set_location(locs["Club Mainstream"])
    db.delete_location(locs["Club Class"].id)
    player._group_buttons[0].click()
    assert session.location.name == "Club Mainstream"
    assert player._group_buttons == []
    assert player._group_row.isHidden()


def test_refresh_nach_dem_lokationsdialog(setup):
    """Player-Teil: refresh_location_group liest die Gruppe neu und raeumt die
    Zeile ab, wenn der Partner fehlt. Den Aufruf aus main prueft
    test_main_liest_gruppe_nach_dem_lokationsdialog_neu."""
    player, session, db, locs = setup
    session.set_location(locs["Club Mainstream"])
    db.delete_location(locs["Club Class"].id)
    player.refresh_location_group()
    assert player._group_row.isHidden()


def test_main_liest_gruppe_nach_dem_lokationsdialog_neu(setup, monkeypatch):
    """Verdrahtung in main (Review PR 238): Der Lokationsdialog loescht die
    Partner-Lokation und schliesst ohne OK. Danach ist die Zeile weg, ohne
    dass jemand auf einen Button klicken muss."""
    import main
    from types import SimpleNamespace
    player, session, db, locs = setup
    session.set_location(locs["Club Mainstream"])
    assert not player._group_row.isHidden()

    class _Dialog:
        def __init__(self, *args, **kwargs):
            pass

        def exec(self):
            db.delete_location(locs["Club Class"].id)
            return main.QDialog.Rejected

        def deleteLater(self):
            pass

    monkeypatch.setattr(main, "LocationDialog", _Dialog)
    fenster = SimpleNamespace(db=db, session=session, player=player,
                              tutorial_engine=None)
    main.P29MainWindow._on_location_button_clicked(fenster)
    assert player._group_row.isHidden()
    assert player._group_buttons == []


def test_kette_ueber_den_dialog_zeigt_ueberall_alle_drei(setup, keep, monkeypatch):
    """intern#311: Class teilt schon mit Mainstream; teilt Mainstream dann mit
    einer dritten Lokation, fiel Class aus der Gruppe."""
    import dialogs_location_program as dlp
    player, session, db, locs = setup
    session.set_location(locs["Club Class"])
    dialog = keep(dlp._LocationSettingsDialog(db, locs["Club Mainstream"]))
    monkeypatch.setattr(dlp.QInputDialog, "getItem",
                        lambda *a, **k: ("Anderer Club", True))
    dialog._on_choose_share()
    assert dialog._group_vbox.count() == 3

    for loc in locs.values():
        session.set_location(loc)
        player.refresh_location_group()
        assert set(player._group_locations) == {x.id for x in locs.values()}
        assert len(player._group_buttons) == 3
