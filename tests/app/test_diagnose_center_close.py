"""Diagnose-Center schliessen, waehrend Test F noch laeuft (intern#304).

Seit owned_dialog wird der Dialog nach dem Schliessen geloescht. Ein noch
laufender QThread als Kind riss dabei den Prozess mit (Qt bricht ab, wenn
ein laufender Thread zerstoert wird). Der Thread wird jetzt beim Schliessen
abgebrochen und vom Dialog geloest, ohne auf dem Main-Thread zu warten.
"""
import time

import pytest
from PySide6.QtCore import QCoreApplication, QEvent
from PySide6.QtWidgets import QWidget

pytest.importorskip("psutil")


def test_schliessen_waehrend_test_f_laeuft(qapp, keep, tmp_path):
    import diagnose_center as dc
    from ui_helpers import owned_dialog

    parent = keep(QWidget())
    with owned_dialog(dc.DiagnoseCenterDialog(str(tmp_path), parent=parent)) as dlg:
        test_f = dlg.findChild(dc.ExternalLoadTest)
        test_f.run_test()
        thread = test_f._thread
        assert thread.isRunning()
        dlg.done(0)                                    # "Schliessen"
    QCoreApplication.sendPostedEvents(None, QEvent.DeferredDelete)

    ende = time.monotonic() + 10
    while thread.isRunning() and time.monotonic() < ende:
        qapp.processEvents()
        time.sleep(0.02)
    qapp.processEvents()
    assert not thread.isRunning()
    assert not dc._RELEASED_THREADS                      # danach nichts mehr gehalten
