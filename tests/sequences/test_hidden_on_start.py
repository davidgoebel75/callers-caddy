"""Ausgeblendete Sequenzen beim Start (intern#205, drei Stufen seit intern#258).

sequences/hidden_sequences_mode: off | on_start | always. on_start startet mit
eingeblendeten roten Sequenzen (wie Rechtsklick), always haelt sie dauerhaft
in der Liste. Umschalten in der Sitzung aendert die Einstellung nicht.
"""
import types

import pytest
from PySide6.QtCore import QSettings, Qt

SWING_THRU = "call_swing_thru"
MAPPED = "Swing Thru"
UNMAPPED = "Heads Frobnicate"           # bewusst ohne Zuordnung
KEY = "sequences/hidden_sequences_mode"


@pytest.fixture
def db(tmp_path, keep):
    from song_db import SongDatabase

    d = keep(SongDatabase(str(tmp_path / "t.db")))
    d.set_call_text_figures(MAPPED, [SWING_THRU], mapped_by="manual")
    d.ids = {"ok": d.insert_sequence([MAPPED]),
             "rot": d.insert_sequence([MAPPED, UNMAPPED])}
    d.recompute_sequence_max_to()
    return d


def _start(db, keep, tmp_path, value=None):
    """Startpfad wie main(): Widget mit Tanzprogramm-Wahl, dann _init_sequences."""
    import main
    from sequences_widget import SequencesWidget

    settings = QSettings(str(tmp_path / "t.ini"), QSettings.IniFormat)
    if value is not None:
        settings.setValue(KEY, value)
    w = keep(SequencesWidget(db, settings=settings))
    w.set_program_bands({20}, defer_load=True)
    win = types.SimpleNamespace(
        db=db, sequences_widget=w, _settings=settings,
        sequence_view_widget=types.SimpleNamespace(set_sequence=lambda *a: None),
        # intern#268/#274: Pull-Takt fuer den Vorbau der Figuren nach dem Start
        pull_starts=[])
    win._figures_pull_timer = types.SimpleNamespace(
        start=lambda: win.pull_starts.append(True))
    win._hidden_sequences_mode = lambda: main.P29MainWindow._hidden_sequences_mode(win)
    main.P29MainWindow._init_sequences(win)
    return w, settings, win


def _ids(w):
    t = w._table
    return {t.item(r, 0).data(Qt.UserRole) for r in range(t.rowCount())}


def test_start_laesst_den_pull_takt_laufen(db, keep, tmp_path):
    """intern#274: Ohne diesen Start gibt es keinen Vorbau der Figuren."""
    _, _, win = _start(db, keep, tmp_path)
    assert win.pull_starts == [True]


def test_pull_takt_laeuft_auch_ohne_sequenzen(keep, tmp_path):
    """Auch nach dem ersten Import in eine leere Sammlung wird vorgebaut."""
    from song_db import SongDatabase

    leer = keep(SongDatabase(str(tmp_path / "leer.db")))
    _, _, win = _start(leer, keep, tmp_path)
    assert win.pull_starts == [True]


def test_standard_aus_rote_sequenz_bleibt_ausgeblendet(db, keep, tmp_path):
    w, _, _ = _start(db, keep, tmp_path)
    assert db.ids["ok"] in _ids(w)
    assert db.ids["rot"] not in _ids(w)


def test_startwert_an_zeigt_rote_sequenz(db, keep, tmp_path):
    w, _, _ = _start(db, keep, tmp_path, value="on_start")
    assert {db.ids["ok"], db.ids["rot"]} <= _ids(w)


def test_umschalten_in_der_sitzung_aendert_den_startwert_nicht(db, keep, tmp_path):
    w, settings, _ = _start(db, keep, tmp_path, value="on_start")
    w.hide_unmapped_sequences()
    assert db.ids["rot"] not in _ids(w)
    assert settings.value(KEY) == "on_start"


def test_einstellung_im_dialog_standard_aus(qapp, tmp_path):
    from settings_dialog import SETTINGS_META, _RESTART_KEYS

    assert SETTINGS_META[KEY]["default"] == "off"
    assert KEY in _RESTART_KEYS


@pytest.mark.parametrize("value, sichtbar", [("on_start", True), ("off", False)])
def test_bestaetigte_lokation_beim_start_behaelt_den_startwert(
        db, keep, tmp_path, monkeypatch, value, sichtbar):
    """Die Lokation bringt eine andere Tanzprogramm-Wahl mit. Das beendet das
    Einblenden wie jeder Programmwechsel - die Bestaetigung beim Start gehoert
    aber noch zum Start, also gilt danach wieder der Startwert."""
    import main
    from PySide6.QtWidgets import QMessageBox

    w, _, win = _start(db, keep, tmp_path, value=value)
    loc = types.SimpleNamespace(name="Club", schedule_list=[])
    win.session = types.SimpleNamespace(location=None)
    win.db = types.SimpleNamespace(find_locations_for_datetime=lambda _dt: [(loc, 1.0)])
    win._set_current_location = lambda _loc: w.set_program_bands({10, 20})
    win._confirm_startup_location = (
        lambda l: main.P29MainWindow._confirm_startup_location(win, l))
    monkeypatch.setattr(QMessageBox, "question", lambda *a, **k: QMessageBox.Yes)

    main.P29MainWindow._auto_detect_location_on_startup(win)

    assert (db.ids["rot"] in _ids(w)) is sichtbar
    assert db.ids["ok"] in _ids(w)


def test_gleiche_programmwahl_laedt_nicht_ein_zweites_mal(db, keep, tmp_path, monkeypatch):
    """Review Thomas zu #129: Bringt die bestaetigte Lokation dieselbe
    Programmwahl mit, endet das Einblenden nicht - dann kein zweites
    Komplett-Laden (2,5 s nach dem Start kann schon Audio laufen)."""
    import main
    from PySide6.QtWidgets import QMessageBox

    w, _, win = _start(db, keep, tmp_path, value="on_start")
    calls = []
    real = w.show_hidden_sequences
    monkeypatch.setattr(w, "show_hidden_sequences", lambda: (calls.append(1), real()))
    loc = types.SimpleNamespace(name="Club", schedule_list=[])
    win.session = types.SimpleNamespace(location=None)
    win.db = types.SimpleNamespace(find_locations_for_datetime=lambda _dt: [(loc, 1.0)])
    win._set_current_location = lambda _loc: w.set_program_bands({20})   # wie beim Start
    win._confirm_startup_location = (
        lambda l: main.P29MainWindow._confirm_startup_location(win, l))
    monkeypatch.setattr(QMessageBox, "question", lambda *a, **k: QMessageBox.Yes)

    main.P29MainWindow._auto_detect_location_on_startup(win)

    assert calls == []
    assert w.showing_hidden and db.ids["rot"] in _ids(w)


def test_stufe_immer_zeigt_rote_mit_programmwahl(db, keep, tmp_path):
    """intern#258 Stufe 3: rote dabei, Programmwahl filtert weiter."""
    w, _, _ = _start(db, keep, tmp_path, value="always")
    assert {db.ids["ok"], db.ids["rot"]} <= _ids(w)
    assert w.including_hidden and not w.showing_hidden
    w.set_program_bands({10, 20})
    assert db.ids["rot"] in _ids(w)


@pytest.mark.parametrize("value, sichtbar", [("on_start", True), ("off", False),
                                             ("always", True)])
def test_app_started_regel_beendet_das_einblenden_nicht(
        db, keep, tmp_path, value, sichtbar):
    """intern#258 Punkt 4: Eine Regel mit "App Started" setzt den Typfilter
    (wie "Sequence set type"); das Einblenden vom Start bleibt. Der erste
    Wechsel danach beendet es bei Stufe 2."""
    import main

    w, _, win = _start(db, keep, tmp_path, value=value)
    win.rule_engine = types.SimpleNamespace(
        broken_user_rules_path=None,
        fire_trigger=lambda _t: w.set_type_filter(""))
    win._auto_detect_location_on_startup = lambda: None

    main.P29MainWindow._finish_startup(win)

    assert (db.ids["rot"] in _ids(w)) is sichtbar
    w.set_program_bands({10, 20})
    assert (db.ids["rot"] in _ids(w)) is (value == "always")


@pytest.mark.parametrize("alt, neu", [("true", "on_start"), ("false", "off"),
                                      (None, "off")])
def test_alter_schalter_wird_einmal_uebernommen(tmp_path, alt, neu):
    import main

    settings = QSettings(str(tmp_path / "t.ini"), QSettings.IniFormat)
    if alt is not None:
        settings.setValue("sequences/show_hidden_on_start", alt)
    win = types.SimpleNamespace(_settings=settings)

    main.P29MainWindow._write_ini_defaults(win)

    assert settings.value(KEY) == neu
    assert settings.value("sequences/show_hidden_on_start") is None


def test_neue_stufe_wird_nicht_ueberschrieben(tmp_path):
    import main

    settings = QSettings(str(tmp_path / "t.ini"), QSettings.IniFormat)
    settings.setValue(KEY, "always")
    settings.setValue("sequences/show_hidden_on_start", "false")
    win = types.SimpleNamespace(_settings=settings)

    main.P29MainWindow._write_ini_defaults(win)

    assert settings.value(KEY) == "always"


def test_stufe_immer_auch_bei_leerer_sammlung(keep, tmp_path):
    """Review: Erstinstallation, danach Import - die roten muessen ohne
    Neustart in der Liste stehen."""
    from song_db import SongDatabase

    leer = keep(SongDatabase(str(tmp_path / "leer.db")))
    w, _, _ = _start(leer, keep, tmp_path, value="always")
    assert w.including_hidden
