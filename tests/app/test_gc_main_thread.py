"""Zyklischer GC nur im Main-Thread (intern#314).

Test F des Diagnose-Centers stuerzte ab: Der GC sprang im psutil-Worker an und
zerstoerte dort Python-eigene Qt-Objekte aus Zyklen, waehrend der Main-Thread
gleichzeitig den Dialog loeschte.
"""
import gc
import threading

import shiboken6
from PySide6.QtCore import QObject, Qt

import gc_main_thread


class _ImZyklus(QObject):
    """Python-eigenes Qt-Objekt mit Selbstbezug: nur der GC raeumt es ab."""

    def __init__(self):
        super().__init__()
        self._ich = self


def _zyklus_mit_zerstoerungs_thread():
    """Legt ein _ImZyklus an, das nur noch per Zyklus lebt. Die Liste nimmt
    den Thread auf, in dem sein C++-Teil zerstoert wird."""
    threads = []
    obj = _ImZyklus()
    obj.destroyed.connect(lambda *_: threads.append(threading.current_thread()),
                          Qt.DirectConnection)
    del obj
    return threads


def _viel_zyklen_muell():
    for _ in range(50_000):
        a = []
        a.append(a)


def test_worker_thread_zerstoert_keine_qt_objekte(qapp):
    gc.collect()
    zerstoert_in = _zyklus_mit_zerstoerungs_thread()

    # Weit ueber der Schwelle der juengsten Generation, in der das Objekt
    # liegt. Mit automatischem GC liefe die Sammlung hier im Worker.
    worker = threading.Thread(target=_viel_zyklen_muell)
    worker.start()
    worker.join()
    assert zerstoert_in == []

    assert gc_main_thread.collect_due() >= 0      # wie der Timer der App
    assert zerstoert_in == [threading.main_thread()]


def test_collect_due_sammelt_nur_wenn_faellig(monkeypatch):
    gesammelt = []
    monkeypatch.setattr(gc, "collect", gesammelt.append)
    monkeypatch.setattr(gc, "get_threshold", lambda: (700, 10, 10))

    for zaehler, erwartet in [((700, 0, 0), -1),
                              ((701, 10, 10), 0),
                              ((701, 11, 10), 1),
                              ((701, 11, 11), 2)]:
        monkeypatch.setattr(gc, "get_count", lambda z=zaehler: z)
        assert gc_main_thread.collect_due() == erwartet
    assert gesammelt == [0, 1, 2]


def test_install_schaltet_auto_gc_ab_und_sammelt_per_timer(qapp):
    gc.enable()
    timer = gc_main_thread.install(qapp)
    try:
        assert not gc.isenabled()
        assert timer.isActive()
        assert timer.thread() is qapp.thread()
    finally:
        timer.stop()
        shiboken6.delete(timer)
        gc.disable()
