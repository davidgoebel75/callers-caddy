"""Sequenz-Editor wird nach dem Schliessen abgeraeumt (intern#303).

_on_sequence_editor legt bei jedem Oeffnen einen neuen SequenceEditorDialog
mit dem Hauptfenster als Parent an. Blieb er nach exec() liegen, sammelten
sich die alten Dialoge samt Highlighter und Timer an; nach 3-6 Oeffnungen
stuerzte die App hart ab (Access Violation / Heap-Beschaedigung in Qt).

Geprueft mit dem echten Dialog und der echten _on_sequence_editor-Methode an
einem Stellvertreter-Fenster; nur exec() ist ersetzt (wuerde blockieren).
"""
from types import SimpleNamespace

import shiboken6
from PySide6.QtCore import QCoreApplication, QEvent
from PySide6.QtWidgets import QWidget


def test_editor_dialog_bleibt_nach_dem_schliessen_nicht_liegen(qapp, keep, tmp_path,
                                                                monkeypatch):
    import main
    from song_db import SongDatabase

    db = keep(SongDatabase(str(tmp_path / "t.db")))

    echt = main.SequenceEditorDialog
    erzeugt = []

    class _Dialog(echt):
        def __init__(self, *a, **k):
            super().__init__(*a, **k)
            erzeugt.append(self)

        def exec(self):
            return 0                         # geschlossen ohne Speichern

    monkeypatch.setattr(main, "SequenceEditorDialog", _Dialog)

    class _Haupt(QWidget):
        _on_sequence_editor = main.P29MainWindow._on_sequence_editor

    win = keep(_Haupt())
    win.db = db
    win.dock_sequences = SimpleNamespace(raise_=lambda: None)

    for _ in range(5):
        win._on_sequence_editor()
        # deleteLater wirkt erst in der Ereignisschleife
        QCoreApplication.sendPostedEvents(None, QEvent.DeferredDelete)

    assert len(erzeugt) == 5
    assert not any(shiboken6.isValid(d) for d in erzeugt)
    assert win.findChildren(echt) == []


def test_editor_dialog_wird_auch_nach_dem_speichern_abgeraeumt(qapp, keep, tmp_path,
                                                               monkeypatch):
    """Ablauf aus dem Issue: bestehende Sequenz bearbeiten und speichern.

    exec() ruft on_saved wie _on_save, damit _after_save waehrend exec()
    mitlaeuft; danach muss der Dialog trotzdem weg sein.
    """
    import main
    from song_db import SongDatabase

    db = keep(SongDatabase(str(tmp_path / "t.db")))
    seq_id = db.insert_sequence(["Circle Left", "Swing Thru"],
                                seq_type="Singer (Corner progression)")

    echt = main.SequenceEditorDialog
    erzeugt = []

    class _Dialog(echt):
        def __init__(self, *a, **k):
            super().__init__(*a, **k)
            erzeugt.append(self)

        def exec(self):
            self._on_saved(self._seq_id, False)   # wie _on_save, Bearbeiten
            return 0

    monkeypatch.setattr(main, "SequenceEditorDialog", _Dialog)

    log = []

    class _Haupt(QWidget):
        _on_sequence_editor = main.P29MainWindow._on_sequence_editor

    win = keep(_Haupt())
    win.db = db
    win.dock_sequences = SimpleNamespace(raise_=lambda: None)
    win.sequences_widget = SimpleNamespace(
        _do_remapping=lambda: log.append("remap"),
        get_filtered_seq_ids=lambda: [seq_id],
        get_current_seq_idx=lambda: 0,
        # intern#215: bearbeitete Sequenz wird wieder markiert
        select_sequence=lambda sid: log.append(("select", sid)))
    win.sequence_view_widget = SimpleNamespace(
        set_sequence=lambda _db, ids, idx: log.append(("set", ids, idx)))

    win._on_sequence_editor(seq_id)
    QCoreApplication.sendPostedEvents(None, QEvent.DeferredDelete)

    assert log == ["remap", ("select", seq_id)]
    assert len(erzeugt) == 1
    assert not shiboken6.isValid(erzeugt[0])
    assert win.findChildren(echt) == []
