"""Zyklischer GC nur im Main-Thread (intern#314).

Der automatische GC von Python laeuft in dem Thread, der gerade Speicher
anfordert: im Audio-Feeder, in einem QThread-Worker, in psutil. Haengt in dem
Moment ein Python-eigenes Qt-Objekt in einem Zyklus (Widget ohne Parent mit
Selbstbezug), zerstoert der GC es dort, ausserhalb des GUI-Threads. Loescht der
Main-Thread gleichzeitig Widgets, stuerzt der Prozess ab (Access Violation in
Test F des Diagnose-Centers).

Darum: automatischen GC aus und auf dem Main-Thread nach denselben
Generationsschwellen sammeln (Muster wie pyqtgraph.util.GarbageCollector).
Audio-Regel: Ein GC-Lauf haelt den GIL, egal in welchem Thread. Er bremst den
Audio-Callback also schon heute; daran aendert die Verlagerung nichts.
"""
import gc

from PySide6.QtCore import QTimer

# Sammeln geht nur zwischen zwei Events. Eine Sekunde laesst bei voller
# Allokation hoechstens eine Sekunde Zyklen-Muell liegen; frei wird er danach.
INTERVAL_MS = 1000


def collect_due() -> int:
    """Sammelt, was der automatische GC jetzt sammeln wuerde: die aelteste
    Generation, deren Zaehler ueber der Schwelle liegt. Gibt sie zurueck,
    -1 wenn nichts faellig war. Nur auf dem Main-Thread aufrufen."""
    t0, t1, t2 = gc.get_threshold()
    c0, c1, c2 = gc.get_count()
    if c0 <= t0:
        return -1
    gen = 2 if c2 > t2 else 1 if c1 > t1 else 0
    gc.collect(gen)
    return gen


def install(parent) -> QTimer:
    """Schaltet den automatischen GC ab und sammelt per Timer auf dem
    Main-Thread. `parent` haelt den Timer (die QApplication)."""
    gc.disable()
    timer = QTimer(parent)
    timer.timeout.connect(collect_due)
    timer.start(INTERVAL_MS)
    return timer
