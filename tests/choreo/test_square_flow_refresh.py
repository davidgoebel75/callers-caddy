"""Square Flow nach geaenderten Daten (intern#277, Review zu PR #209)."""
from types import SimpleNamespace

from caddy.choreo import flow_worker
from caddy.choreo.square_flow_widget import SquareFlowWidget
from i18n import _t
from test_square_flow_widget import _FakeWorker, _result, _Settings

CALLS, KIND = ["Heads Square Thru 4", "Allemande Left"], "Static Set ➔ Resolve"


def _widget(keep, monkeypatch, seq_id=7):
    monkeypatch.setattr(flow_worker, "SquareFlowWorker", _FakeWorker)
    settings = _Settings(enabled=True)
    w = keep(SquareFlowWidget(settings=settings))
    w.set_sequence(CALLS, KIND, seq_id=seq_id, data_version=5)
    result = _result()
    w._on_ready(w._token, result)
    return w, settings, result


def test_gleiches_ergebnis_laesst_die_animation_laufen(keep, monkeypatch):
    w, _, result = _widget(keep, monkeypatch)
    w._seek(5.0)
    w.play()
    w.set_sequence(CALLS, KIND, seq_id=7, data_version=6)
    w._on_ready(w._token, result)            # aus dem Speicher: dasselbe Objekt
    assert w._beat == 5.0 and w._timer.isActive()
    w.pause()


def test_wieder_einschalten_zeigt_wieder_den_status(keep, monkeypatch):
    """Dasselbe Ergebnis-Objekt ausserhalb einer Datenaenderung wird normal gezeigt."""
    w, settings, result = _widget(keep, monkeypatch)
    w.set_sequence(CALLS, KIND, seq_id=7, data_version=6)
    w._on_ready(w._token, result)
    settings.vals["square_flow/enabled"] = False
    w.reload_settings()
    settings.vals["square_flow/enabled"] = True
    w.reload_settings()
    w._on_ready(w._token, result)
    assert w._status.text() != _t("sf_disabled")


def test_einschalten_mit_neuem_datenstand_zeigt_den_status(keep, monkeypatch):
    """Review #209: Aus, Daten aendern sich ohne Meldung, wieder an. Die erneute
    Meldung der Sequenz verdraengt den Auftrag aus reload_settings als Refresh;
    dessen Ergebnis ist dasselbe Objekt. Der Status darf nicht "ausgeschaltet"
    bleiben, die Animation laeuft trotzdem weiter."""
    w, settings, result = _widget(keep, monkeypatch)
    w._seek(5.0)
    settings.vals["square_flow/enabled"] = False
    w.reload_settings()
    assert w._status.text() == _t("sf_disabled")
    settings.vals["square_flow/enabled"] = True
    w.reload_settings()                              # stellt einen Auftrag
    w.set_sequence(CALLS, KIND, seq_id=7, data_version=6)   # neuer Stand: Refresh
    assert w._token == w._refresh_token
    w._on_ready(w._token, result)                    # aus dem Speicher: dasselbe Objekt
    assert w._status.text() != _t("sf_disabled")
    assert w._beat == 5.0                            # Animation nicht zurueckgesetzt


def test_einschalten_mit_neuem_datenstand_zeigt_die_call_zeile(keep, monkeypatch):
    """Review #209 (ohne Muss): Im selben Fall blieb die Call-Zeile unter dem
    Square leer, bis der naechste Call drankam."""
    w, settings, result = _widget(keep, monkeypatch)
    w._seek(5.0)
    vorher = w._call_label.text()
    assert vorher
    settings.vals["square_flow/enabled"] = False
    w.reload_settings()
    settings.vals["square_flow/enabled"] = True
    w.reload_settings()
    w.set_sequence(CALLS, KIND, seq_id=7, data_version=6)
    w._on_ready(w._token, result)
    assert w._call_label.text() == vorher


def test_aus_und_ein_bei_beat_0_zeigt_die_call_zeile(keep, monkeypatch):
    """Auf develop blieb die Zeile schon bei Beat 0 nach blossem Aus und Ein leer."""
    w, settings, result = _widget(keep, monkeypatch)
    vorher = w._call_label.text()
    assert vorher
    settings.vals["square_flow/enabled"] = False
    w.reload_settings()
    settings.vals["square_flow/enabled"] = True
    w.reload_settings()
    w._on_ready(w._token, result)
    assert w._call_label.text() == vorher


def test_textgleiche_andere_sequenz_rechnet_unter_ihrer_id(keep, monkeypatch):
    w, _, _ = _widget(keep, monkeypatch)
    w.set_sequence(CALLS, KIND, seq_id=8, data_version=6)
    assert w._worker.jobs[-1][3] == 8


def test_gescheiterter_lauf_raeumt_auf_und_wird_wiederholt(keep, monkeypatch):
    w, _, _ = _widget(keep, monkeypatch)
    w.set_sequence(CALLS, KIND, seq_id=7, data_version=6)
    w._on_ready(w._token, {"error": "kaputt"})
    assert w._result is None and w._tl is None
    assert w._status.text() == "kaputt"
    w.set_skin(None)                         # Theme-Wechsel holt nichts Altes zurueck
    assert w._status.text() == "kaputt"
    jobs = len(w._worker.jobs)
    w.set_sequence(CALLS, KIND, seq_id=7, data_version=6)
    assert len(w._worker.jobs) == jobs + 1


# --- Verdrahtung in main.py ---------------------------------------------------

def test_push_gibt_den_datenstand_mit():
    import main
    got = []
    view = SimpleNamespace(current_calls=lambda: CALLS, current_sequence_type=lambda: KIND,
                           current_sequence_id=lambda: 7)
    win = SimpleNamespace(
        sequence_view_widget=view, db=SimpleNamespace(sequence_data_version=lambda: 42),
        square_flow_widget=SimpleNamespace(set_sequence=lambda *a, **k: got.append(k)))
    main.P29MainWindow._push_sequence_to_square_flow(win)
    assert got == [{"seq_id": 7, "data_version": 42}]


def _fake_window(log):
    view = SimpleNamespace(shown_state=lambda: "gezeigt",
                           restore_shown=lambda state: log.append(("zeigen", state)))
    return SimpleNamespace(
        sequence_view_widget=view,
        sequences_widget=SimpleNamespace(_do_remapping=lambda: log.append("remapping")))


def test_remapping_zeigt_die_sequenz_danach_wieder():
    import main
    log = []
    main.P29MainWindow._remap_keeping_shown(_fake_window(log))
    assert log == ["remapping", ("zeigen", "gezeigt")]


def test_mapping_import_zeigt_die_sequenz_neu(monkeypatch, tmp_path):
    import main
    path = tmp_path / "maps.json"
    path.write_text("{}", encoding="utf-8")
    monkeypatch.setattr(main.QFileDialog, "getOpenFileName",
                        lambda *a, **k: (str(path), ""))
    monkeypatch.setattr(main.QMessageBox, "information", lambda *a, **k: None)
    monkeypatch.setattr(main, "run_mapping_import", lambda *a: {
        "written": 1, "new": 1, "identical": 0, "kept": 0, "taken": 0, "custom": 0,
        "unknown_figures": [], "skipped": []})
    log = []
    win = _fake_window(log)
    win._settings = SimpleNamespace(value=lambda *a: "", setValue=lambda *a: None)
    win.db = None
    win._remap_keeping_shown = lambda: main.P29MainWindow._remap_keeping_shown(win)
    main.P29MainWindow._on_mapping_import(win)
    assert log == ["remapping", ("zeigen", "gezeigt")]


def _editor(monkeypatch, versions):
    import main

    class _Dialog:
        def __init__(self, *a, **k):
            pass

        def exec(self):
            return 0                         # geschlossen ohne Speichern

        def deleteLater(self):               # intern#303: Dialog wird abgeraeumt
            pass

    monkeypatch.setattr(main, "SequenceEditorDialog", _Dialog)
    log = []
    win = _fake_window(log)
    it = iter(versions)
    win.db = SimpleNamespace(sequence_data_version=lambda: next(it))
    win.dock_sequences = SimpleNamespace(raise_=lambda: None)
    main.P29MainWindow._on_sequence_editor(win, 7)
    return log


def test_editor_ohne_speichern_mit_zuordnung_zeigt_neu(monkeypatch):
    assert _editor(monkeypatch, [5, 6]) == [("zeigen", "gezeigt")]


def test_editor_ohne_aenderung_zeigt_nichts_neu(monkeypatch):
    assert _editor(monkeypatch, [5, 5]) == []


def test_zahnrad_geht_ueber_main(keep, monkeypatch, quelltext):
    import main
    import sequences_widget as sw
    monkeypatch.setattr(sw.QMessageBox, "question", lambda *a, **k: sw.QMessageBox.Yes)
    monkeypatch.setattr(sw.QMessageBox, "information", lambda *a, **k: None)
    log = []
    stats = dict.fromkeys(
        ("total_unique_texts", "mapped", "unmapped", "auto", "manual", "inferred"), 0)
    fake = SimpleNamespace(
        db=SimpleNamespace(get_sequence_count=lambda: 1, get_mapping_stats=lambda: stats),
        on_remap=lambda: log.append("main"), _do_remapping=lambda: log.append("selbst"))
    sw.SequencesWidget._on_remapping(fake)
    assert log == ["main"]
    # Die Verdrahtung selbst: ohne diese Zeile bliebe das Zahnrad beim alten Weg
    assert (quelltext.code("self.sequences_widget.on_remap = self._remap_keeping_shown")
            in quelltext(main.P29MainWindow))


def test_ohne_animation_bleibt_die_call_zeile_beim_refresh_leer(keep, monkeypatch):
    """Review #215 (ohne Muss): Ohne Animation setzt das erste Ergebnis keine
    Call-Zeile. Nach neuem Datenstand mit demselben Ergebnis darf sie nicht
    ploetzlich einen Call zeigen."""
    monkeypatch.setattr(flow_worker, "SquareFlowWorker", _FakeWorker)
    w = keep(SquareFlowWidget(settings=_Settings(enabled=True)))
    w.set_sequence(CALLS, KIND, seq_id=7, data_version=5)
    result = _result()
    result["animation"] = None
    w._on_ready(w._token, result)
    vorher = w._call_label.text()
    w.set_sequence(CALLS, KIND, seq_id=7, data_version=6)
    w._on_ready(w._token, result)
    assert w._call_label.text() == vorher
