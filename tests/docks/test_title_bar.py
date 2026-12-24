"""Eigene Dock-Titelleiste: nur angedockt und nur in Skins, die sie wollen."""
import os

import pytest
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QDockWidget, QMainWindow, QWidget

from caddy.docks import title_bar

SRC = os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(__file__))), "src")


class _Skin:
    icon_dir = ""

    def __init__(self, **colors):
        self.values = colors

    def color(self, key, fallback="#ff00ff"):
        return self.values.get(key, fallback)

    def colors(self):
        return dict(self.values)


@pytest.fixture
def dock(qapp, keep):
    window = keep(QMainWindow())
    dock = QDockWidget("Uhr", window)
    dock.setObjectName("dock_clock")
    dock.setWidget(QWidget())
    window.addDockWidget(Qt.RightDockWidgetArea, dock)
    window.resize(600, 400)
    window.show()
    qapp.processEvents()
    return dock


def test_angedockt_eigene_leiste_abgedockt_windows_rahmen(dock):
    bar = title_bar.install(dock, _Skin(dock_titlebar="elbow"))
    assert dock.titleBarWidget() is bar
    dock.setFloating(True)
    # sofort, nicht erst im naechsten Tick: Regeln geben danach das Audio frei
    assert dock.titleBarWidget() is None
    assert not dock.windowFlags() & Qt.FramelessWindowHint
    dock.setFloating(False)
    assert dock.titleBarWidget() is bar


def test_skin_ohne_schluessel_behaelt_qt_leiste_und_wechsel_live(dock):
    skin = _Skin()
    bar = title_bar.install(dock, skin)
    assert dock.titleBarWidget() is None
    skin.values["dock_titlebar"] = "elbow"
    bar.apply_skin()
    assert dock.titleBarWidget() is bar
    skin.values.clear()
    bar.apply_skin()
    assert dock.titleBarWidget() is None


def test_tausch_meldet_kein_schliessen(dock):
    """Sonst merken sich Handler die Position neu oder bauen Lazy-Docks auf."""
    skin = _Skin()
    bar = title_bar.install(dock, skin)
    dock.setFloating(True)
    dock.setFloating(False)
    seen = []
    dock.visibilityChanged.connect(seen.append)
    skin.values["dock_titlebar"] = "elbow"
    bar.apply_skin()
    assert seen == []


def test_kein_tausch_waehrend_des_ziehens(dock, qapp, monkeypatch):
    bar = title_bar.install(dock, _Skin(dock_titlebar="elbow"))

    class _Held:
        buttons = Qt.LeftButton

        @classmethod
        def mouseButtons(cls):
            return cls.buttons

    monkeypatch.setattr(title_bar, "QGuiApplication", _Held)
    dock.setFloating(True)
    assert dock.titleBarWidget() is bar
    _Held.buttons = Qt.NoButton
    bar.sync()
    assert dock.titleBarWidget() is None


def test_schmales_dock_titel_vor_knoepfen(dock):
    bar = title_bar.install(dock, _Skin(dock_titlebar="elbow"), lambda pos: None)
    bar.resize(400, bar.HEIGHT)
    assert not bar.btn_options.isHidden() and not bar.btn_float.isHidden()
    bar.resize(70, bar.HEIGHT)
    assert bar.btn_options.isHidden() and not bar.btn_close.isHidden()


def test_verdrahtung_in_main():
    """Einbau vor _restore_layout(), Auffrischen beim Skin-Wechsel."""
    with open(os.path.join(SRC, "main.py"), encoding="utf-8") as f:
        source = f.read()
    assert (source.index("self._install_dock_title_bars()\n")
            < source.index("        self._restore_layout()\n"))
    assert "for bar in self._dock_title_bars:\n                bar.apply_skin()" in source
