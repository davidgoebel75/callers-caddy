"""Call-Mapping-Dialog: Vorschlags-Haeppchen nach dem Schliessen (intern#304).

Seit owned_dialog wird der Dialog nach exec() geloescht. Die Vorschlaege
laufen in QTimer.singleShot-Haeppchen; ohne den Dialog als Kontext feuerte
das naechste Haeppchen nach "Abbrechen" auf die geloeschte Tabelle
(RuntimeError: Internal C++ object (QTableWidget) already deleted).
Gefunden mit tools/benchmark/massentest.py (PR #229).
"""
import sys

import pytest
from PySide6.QtCore import QCoreApplication, QEvent
from PySide6.QtWidgets import QApplication, QWidget


@pytest.fixture
def db(tmp_path, keep):
    from song_db import SongDatabase

    d = keep(SongDatabase(str(tmp_path / "t.db")))
    d.insert_sequence(["Heads Pass The Ocean & Swing Thru", "Swing Thru"])
    return d


def test_abbrechen_waehrend_vorschlaege_laufen(qapp, keep, db, monkeypatch):
    import sequence_mapper
    import sequences_widget
    from ui_helpers import owned_dialog

    monkeypatch.setattr(sequence_mapper, "_fuzzy_cache", (None, {}))  # kalt
    monkeypatch.setattr(sequences_widget.QMessageBox, "information",
                        lambda *a, **k: None)
    fehler = []
    monkeypatch.setattr(sys, "excepthook", lambda *exc: fehler.append(exc[1]))

    parent = keep(QWidget())
    with owned_dialog(sequences_widget.CallMappingDialog(db, parent)) as dlg:
        dlg.show()
        QApplication.processEvents()     # _load_deferred plant die Haeppchen
        assert dlg._pending_texts        # Vorschlaege stehen noch aus
        dlg.reject()
    QCoreApplication.sendPostedEvents(None, QEvent.DeferredDelete)
    for _ in range(20):
        QApplication.processEvents()

    assert fehler == []
