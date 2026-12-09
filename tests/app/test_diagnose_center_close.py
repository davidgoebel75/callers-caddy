"""Diagnose-Center schliessen, waehrend Test F noch laeuft (intern#304).

Seit owned_dialog wird der Dialog nach dem Schliessen geloescht. Ein noch
laufender QThread als Kind riss dabei den Prozess mit (Qt bricht ab, wenn
ein laufender Thread zerstoert wird). Der Thread wird jetzt beim Schliessen
abgebrochen und vom Dialog geloest, ohne auf dem Main-Thread zu warten.
"""
import threading
import time

import pytest
from PySide6.QtCore import QCoreApplication, QEvent, Qt
from PySide6.QtWidgets import QWidget

pytest.importorskip("psutil")


def _laeuft(thread):
    try:
        return thread.isRunning()
    except RuntimeError:            # mit dem Dialog geloescht, lief also nicht mehr
        return False


def _warte_auf_ende(qapp, thread):
    ende = time.monotonic() + 10
    while _laeuft(thread) and time.monotonic() < ende:
        qapp.processEvents()
        time.sleep(0.02)
    qapp.processEvents()
    return not _laeuft(thread)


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

    assert _warte_auf_ende(qapp, thread)
    dc._wait_released_threads()                        # was beim App-Ende laeuft
    assert not dc._RELEASED_THREADS


def test_schliessen_nach_worker_ende_vor_dessen_auswertung(qapp, keep, tmp_path):
    """Review #228: Der Worker hat finished schon gesendet, _on_worker_finished
    steht aber noch in der Warteschlange, als der Dialog zugeht. Frueher steckte
    das einzige quit() in diesem Slot; release_on_close trennte ihn, und der
    Thread lief ewig weiter."""
    import diagnose_center as dc
    from ui_helpers import owned_dialog

    parent = keep(QWidget())
    with owned_dialog(dc.DiagnoseCenterDialog(str(tmp_path), parent=parent)) as dlg:
        test_f = dlg.findChild(dc.ExternalLoadTest)
        test_f.run_test()
        thread = test_f._thread
        worker_done = threading.Event()
        # DirectConnection: setzt das Event im Worker-Thread, ohne dass hier
        # Events laufen (ein langsamer Rechner liefe sonst durch den anderen Zweig)
        test_f._worker.finished.connect(worker_done.set, Qt.DirectConnection)
        test_f._worker.cancel()
        assert worker_done.wait(10)     # Worker endet, ohne dass Events laufen
        dlg.done(0)
    QCoreApplication.sendPostedEvents(None, QEvent.DeferredDelete)

    assert _warte_auf_ende(qapp, thread)
    dc._wait_released_threads()
    assert not dc._RELEASED_THREADS
