"""Eigene Dock-Titelleiste: nur angedockt und nur in Skins, die sie wollen."""
import json
import os

import pytest
from PySide6.QtCore import QPoint, Qt
from PySide6.QtGui import QColor, QGuiApplication
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QDockWidget, QMainWindow, QWidget

from caddy.docks import title_bar
from i18n import _t
from skin_manager import SkinManager

SRC = os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(__file__))), "src")
ON = {"dock_titlebar": "on", "title_bg": "#204060", "title_text": "#ffffff"}
# Stufe links (10 px bis unten), rechts nur oben: beide Enden unterscheidbar
STEP_SVG = ('<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 60 30">'
            '<path fill="{{title_color}}" d="M0 0H60V20H10V30H0Z"/>'
            '<rect id="text" x="16" y="0" width="40" height="20" fill="none"/></svg>')


@pytest.fixture
def skins(tmp_path):
    """Schreibt einen Skin und laedt ihn: skins("name", farben, svg) -> SkinManager."""
    mgr = SkinManager(str(tmp_path))

    def load(name, colors, svg=None):
        d = tmp_path / "skins" / name
        d.mkdir(parents=True, exist_ok=True)
        (d / "skin.json").write_text(json.dumps({"colors": colors}), encoding="utf-8")
        (d / "skin.qss").write_text("", encoding="utf-8")
        if svg is not None:
            (d / "dock_title.svg").write_text(svg, encoding="utf-8")
        assert mgr.load(name)
        return mgr
    return load


class _Mouse:
    buttons = Qt.NoButton

    @classmethod
    def mouseButtons(cls):
        return cls.buttons


@pytest.fixture
def mouse(monkeypatch):
    """Eigener Mauszustand: QTest.mouseDClick aus anderen Tests laesst die linke
    Taste fuer Qt gedrueckt, und dann tauscht die Leiste mit Absicht nicht."""
    monkeypatch.setattr(_Mouse, "buttons", Qt.NoButton)
    monkeypatch.setattr(title_bar, "QGuiApplication", _Mouse)
    return _Mouse


@pytest.fixture
def dock(qapp, keep, mouse):
    window = keep(QMainWindow())
    dock = QDockWidget("Uhr", window)
    dock.setObjectName("dock_clock")
    dock.setWidget(QWidget())
    window.addDockWidget(Qt.RightDockWidgetArea, dock)
    window.resize(600, 400)
    window.show()
    qapp.processEvents()
    return dock


def _pixels(bar, width):
    bar.resize(width, bar.sizeHint().height())
    image = bar.grab().toImage()
    return lambda x, y: image.pixelColor(x, y)


def test_angedockt_eigene_leiste_abgedockt_windows_rahmen(dock, skins):
    bar = title_bar.install(dock, skins("eigener", ON))
    assert dock.titleBarWidget() is bar
    dock.setFloating(True)
    # sofort, nicht erst im naechsten Tick: Regeln geben danach das Audio frei
    assert dock.titleBarWidget() is None
    assert not dock.windowFlags() & Qt.FramelessWindowHint
    dock.setFloating(False)
    assert dock.titleBarWidget() is bar


def test_skin_ohne_schluessel_behaelt_qt_leiste_und_wechsel_live(dock, skins):
    bar = title_bar.install(dock, skins("alt", {}))
    assert dock.titleBarWidget() is None
    skins("eigener", ON)
    bar.apply_skin()
    assert dock.titleBarWidget() is bar
    skins("alt", {})
    bar.apply_skin()
    assert dock.titleBarWidget() is None


def test_kein_mitgelieferter_skin_schaltet_sie_ein():
    mgr = SkinManager(SRC)
    for name in mgr.list_skins():
        assert mgr.load(name)
        assert mgr.color("dock_titlebar", "") == "", name


def test_ohne_svg_gerader_balken_farbe_je_dock(dock, skins):
    bar = title_bar.install(dock, skins("eigener", ON))
    bottom = bar.sizeHint().height() - 1
    pixel = _pixels(bar, 300)
    assert {pixel(x, y).name() for x in (0, 299) for y in (0, bottom)} == {"#204060"}
    skins("bunt", {**ON, "dock_clock_title": "#aa3300"})
    bar.apply_skin()
    assert _pixels(bar, 300)(0, 0) == QColor("#aa3300")


@pytest.mark.parametrize("width", [200, 500])
def test_svg_gibt_form_vor_enden_fest_mitte_gestreckt(dock, skins, width):
    bar = title_bar.install(dock, skins("eigener", ON, STEP_SVG))
    assert bar.sizeHint().height() == 30
    pixel = _pixels(bar, width)
    color = QColor("#204060")
    assert pixel(4, 27) == color          # Fuss links
    for x in (14, width // 2, width - 4):   # daneben nichts, egal wie breit
        assert pixel(x, 27) != color
        assert pixel(x, 1) == color


def test_skin_wechsel_nimmt_form_wieder_weg(dock, skins):
    bar = title_bar.install(dock, skins("eigener", ON, STEP_SVG))
    skins("schlicht", ON)
    bar.apply_skin()
    assert _pixels(bar, 300)(150, bar.sizeHint().height() - 1) == QColor("#204060")


def test_kaputte_svg_faellt_auf_geraden_balken_zurueck(dock, skins, capsys):
    bar = title_bar.install(dock, skins("eigener", ON, "kaputt"))
    assert _pixels(bar, 300)(150, bar.sizeHint().height() - 1) == QColor("#204060")
    assert "dock_title.svg" in capsys.readouterr().out


def test_unlesbare_svg_bricht_skin_wechsel_nicht_ab(dock, skins, monkeypatch, capsys):
    import builtins
    bar = title_bar.install(dock, skins("eigener", ON, STEP_SVG))
    real = builtins.open

    def locked(path, *args, **kwargs):
        if str(path).endswith("dock_title.svg"):
            raise PermissionError("gesperrt")
        return real(path, *args, **kwargs)

    monkeypatch.setattr(builtins, "open", locked)
    bar.apply_skin()
    assert _pixels(bar, 300)(150, bar.sizeHint().height() - 1) == QColor("#204060")
    assert "gesperrt" in capsys.readouterr().out


def test_tausch_meldet_kein_schliessen(dock, skins):
    """Sonst merken sich Handler die Position neu oder bauen Lazy-Docks auf."""
    bar = title_bar.install(dock, skins("alt", {}))
    dock.setFloating(True)
    dock.setFloating(False)
    seen = []
    dock.visibilityChanged.connect(seen.append)
    skins("eigener", ON)
    bar.apply_skin()
    assert dock.titleBarWidget() is bar
    assert seen == []


def test_kein_tausch_waehrend_des_ziehens(dock, skins, mouse):
    bar = title_bar.install(dock, skins("eigener", ON))
    mouse.buttons = Qt.LeftButton
    dock.setFloating(True)
    assert dock.titleBarWidget() is bar
    mouse.buttons = Qt.NoButton
    bar.sync()
    assert dock.titleBarWidget() is None


def _drag(dock, target):
    """Zieht das Dock wirklich mit der Maus an `target` (im Hauptfenster)."""
    window = dock.parent()
    handle, start = window.windowHandle(), dock.mapTo(window, QPoint(20, 10))
    QTest.mousePress(handle, Qt.LeftButton, Qt.NoModifier, start)
    for step in range(1, 13):
        QTest.mouseMove(handle, start + (target - start) * step / 12)
        QTest.qWait(5)
    assert dock.isFloating()
    QTest.mouseRelease(handle, Qt.LeftButton, Qt.NoModifier, target)
    QTest.qWait(400)   # Tausch wartet 50 ms, dazu Qts Umbau und Andock-Animation


@pytest.fixture
def real_mouse(dock, monkeypatch):
    """Echter Tastenzustand. Das Zentral-Widget muss sein: Ohne es zeigt sich
    der Fehler aus PR #265 nicht."""
    monkeypatch.setattr(title_bar, "QGuiApplication", QGuiApplication)
    window = dock.parent()
    window.setCentralWidget(QWidget())
    # Rest aus anderen Tests (siehe mouse): Loslassen setzt Qt zurueck
    QTest.mouseRelease(window.windowHandle(), Qt.LeftButton, Qt.NoModifier, QPoint(1, 1))
    QTest.qWait(20)
    assert QGuiApplication.mouseButtons() == Qt.NoButton


def test_mit_der_maus_herausgezogen_behaelt_windows_rahmen(dock, skins, real_mouse):
    """Beim Loslassen baut Qt das Fenster um und blendet es kurz aus. Ein Tausch
    genau dann liess es rahmenlos zurueck, nicht mehr zu greifen."""
    bar = title_bar.install(dock, skins("eigener", ON))
    _drag(dock, dock.parent().rect().bottomRight() + QPoint(300, 200))
    assert dock.isFloating() and dock.isVisible()
    assert dock.titleBarWidget() is None
    assert not dock.windowFlags() & Qt.FramelessWindowHint
    dock.setFloating(False)
    QTest.qWait(20)
    assert dock.titleBarWidget() is bar


def test_mit_der_maus_an_andere_seite_gezogen_behaelt_eigene_leiste(
        dock, skins, real_mouse):
    window = dock.parent()
    bar = title_bar.install(dock, skins("eigener", ON))
    _drag(dock, QPoint(5, window.height() // 2))
    assert not dock.isFloating()
    assert window.dockWidgetArea(dock) == Qt.LeftDockWidgetArea
    assert dock.titleBarWidget() is bar and bar.isVisible()


def test_abdocken_bei_gedrueckter_taste_laesst_geometrie_stehen(dock, skins, real_mouse):
    """Doppelklick auf die Leiste oder eine Regel: Der Tausch wartet auf das
    Loslassen, darf das Fenster dann aber nicht verschieben oder verkleinern."""
    title_bar.install(dock, skins("eigener", ON))
    handle = dock.parent().windowHandle()
    for _ in range(2):
        QTest.mousePress(handle, Qt.LeftButton, Qt.NoModifier, QPoint(5, 5))
        dock.setFloating(True)
        dock.setGeometry(200, 150, 300, 250)
        QTest.mouseRelease(handle, Qt.LeftButton, Qt.NoModifier, QPoint(5, 5))
        QTest.qWait(150)
        assert dock.titleBarWidget() is None
        assert dock.geometry().getRect() == (200, 150, 300, 250)
        dock.setFloating(False)
        QTest.qWait(20)


def test_ueber_den_oberen_bildrand_gezogen_bleibt_greifbar(dock, skins, real_mouse):
    window = dock.parent()
    window.move(100, 0)
    QTest.qWait(20)
    title_bar.install(dock, skins("eigener", ON))
    top = dock.screen().availableGeometry().top()
    _drag(dock, QPoint(300, top - 10 - window.geometry().y()))
    assert dock.isFloating()
    assert dock.frameGeometry().top() >= top


@pytest.mark.parametrize("height", [10, 512])
def test_svg_mit_unbrauchbarer_hoehe_ergibt_geraden_balken(dock, skins, capsys, height):
    svg = f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 60 {height}"/>'
    bar = title_bar.install(dock, skins("eigener", ON, svg))
    assert bar.sizeHint().height() == 26
    assert "dock_title.svg" in capsys.readouterr().out


def test_knoepfe_benannt_und_folgen_den_dock_features(dock, skins):
    bar = title_bar.install(dock, skins("eigener", ON))
    bar.resize(400, 26)
    for button, key in ((bar.btn_float, "dock_title_float"),
                        (bar.btn_close, "dock_title_close")):
        assert button.toolTip() == button.accessibleName() == _t(key) != key
        assert not button.isHidden()
    dock.setFeatures(QDockWidget.DockWidgetMovable)
    assert bar.btn_float.isHidden() and bar.btn_close.isHidden()


def test_ausgeblendet_keine_eigene_leiste(dock, skins, qapp):
    """Sonst merkt sich Qt beim Abdocken falsche Rahmenmasse (nur mit echtem
    Windows-Rahmen messbar)."""
    bar = title_bar.install(dock, skins("eigener", ON))
    dock.hide()
    assert dock.titleBarWidget() is None
    dock.show()
    qapp.processEvents()
    assert dock.titleBarWidget() is bar


def test_umdocken_ohne_signal_gibt_leiste_zurueck(dock, skins, qapp):
    """Wie _reset_layout(): Qt dockt an, ohne topLevelChanged zu melden."""
    window = dock.parent()
    tab = QDockWidget("Playlist", window)
    bar = title_bar.install(dock, skins("eigener", ON))
    dock.setFloating(True)
    window.removeDockWidget(dock)
    dock.setFloating(False)
    dock.setVisible(True)
    window.addDockWidget(Qt.RightDockWidgetArea, dock)
    window.tabifyDockWidget(dock, tab)
    qapp.processEvents()
    assert not dock.isFloating()
    assert dock.titleBarWidget() is bar


def test_schmales_dock_titel_vor_abdocken_knopf(dock, skins):
    bar = title_bar.install(dock, skins("eigener", ON))
    bar.resize(60, 26)
    assert bar.btn_float.isHidden() and not bar.btn_close.isHidden()


def test_main_baut_leisten_ein_und_frischt_sie_beim_skin_wechsel_auf(dock, skins):
    from unittest.mock import MagicMock

    import main
    window = dock.parent()
    window.skin_mgr = skins("eigener", ON)
    main.P29MainWindow._install_dock_title_bars(window)
    assert dock.titleBarWidget() is window._dock_title_bars[0]
    # Skin-Wechsel ueber den echten Weg, uebrige Widgets sind Attrappen
    skins("alt", {})
    fake = MagicMock()
    fake.skin_mgr = window.skin_mgr
    fake._dock_title_bars = window._dock_title_bars
    assert main.P29MainWindow._apply_skin(fake, "alt")
    assert dock.titleBarWidget() is None


def test_main_baut_leisten_vor_dem_layout_ein(quelltext):
    """Wiederhergestellte Docks haben sie so gleich; der Start laeuft hier nicht."""
    import main
    source = quelltext(main.P29MainWindow.__init__)
    assert (source.index(quelltext.code("self._install_dock_title_bars()"))
            < source.index(quelltext.code("self._restore_layout()")))
