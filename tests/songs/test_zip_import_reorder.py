"""ZIP-Import: Musik-Dateien per Drag & Drop sortieren (oben = Hauptlied).

Der Test zieht wirklich, denn erst nach dem Drop raeumt Qt in startDrag() auf
und loescht bei einer MoveAction die markierte Zeile. Eigener Prozess mit der
Plattform "minimal": "offscreen" kann kein Drag & Drop.
"""
import os
import subprocess
import sys

import pytest

SRC_DIR = os.path.join(os.path.dirname(__file__), "..", "..", "src")

_DRAG = """
import sys
sys.path.insert(0, sys.argv[1])
src, dst, lower_half = (int(a) for a in sys.argv[2:])
from PySide6.QtCore import QPoint, Qt, QTimer
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication
app = QApplication([])
from zip_import_dialog import _editable_item, _play_item, _readonly_item, _ReorderTableWidget
t = _ReorderTableWidget()
for r, name in enumerate("abc"):
    t.insertRow(r)
    t.setItem(r, 0, _readonly_item(name, data="/zip/" + name))
    t.setItem(r, 1, _editable_item(name))
    t.setItem(r, 2, _play_item())
t.on_reorder = lambda: print("reorder")
t.resize(400, 200)
t.show()
QTest.qWaitForWindowExposed(t)
window = t.windowHandle()

def pos(row, y):
    return t.viewport().mapTo(t, QPoint(40, t.visualRect(t.model().index(row, 0)).top() + y))

goal = pos(dst, 25 if lower_half else 5)
QTest.mousePress(window, Qt.LeftButton, Qt.NoModifier, pos(src, 15))
QTimer.singleShot(20, lambda: QTest.mouseMove(window, goal + QPoint(5, 0)))
QTimer.singleShot(40, lambda: QTest.mouseMove(window, goal))
QTimer.singleShot(60, lambda: QTest.mouseRelease(window, Qt.LeftButton, Qt.NoModifier, goal))
QTimer.singleShot(5000, lambda: QTest.keyClick(window, Qt.Key_Escape))    # Notbremse
t.startDrag(Qt.MoveAction)
print(*(t.item(r, 0).data(Qt.UserRole) for r in range(t.rowCount())))
"""


@pytest.mark.parametrize("src, dst, lower_half, expected", [
    (2, 0, 0, ["reorder", "/zip/c /zip/a /zip/b"]),
    (0, 2, 1, ["reorder", "/zip/b /zip/c /zip/a"]),
    (1, 1, 1, ["/zip/a /zip/b /zip/c"]),
], ids=["nach oben", "nach unten", "auf sich selbst"])
def test_ziehen_behaelt_alle_dateien(src, dst, lower_half, expected):
    run = subprocess.run(
        [sys.executable, "-c", _DRAG, SRC_DIR, str(src), str(dst), str(lower_half)],
        env={**os.environ, "QT_QPA_PLATFORM": "minimal"},
        capture_output=True, text=True, timeout=60)
    assert run.returncode == 0, run.stderr[-800:]
    assert run.stdout.splitlines() == expected
