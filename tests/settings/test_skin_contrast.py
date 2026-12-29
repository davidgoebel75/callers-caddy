"""Mitgelieferte Skins: Text, Links und Icons flacher Knoepfe auf dem
Widget-Hintergrund gut lesbar (intern#312).

Die Filterspalte im Sequenzen-Fenster liegt auf widget_bg. Dort stehen Text,
die Links "alle zuruecksetzen"/"zuruecksetzen" (focus_border) und die flachen
Knoepfe Pfeil/Trichter, deren Icons in `text` eingefaerbt werden.
Mindestwert 4.5:1 nach WCAG AA fuer normalen Text.
"""
import os
import re

import pytest

from skin_manager import SkinManager

SRC_DIR = os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(__file__))), "src")
_MIN = 4.5


def _luminance(hex_color):
    h = hex_color.lstrip("#")[:6]
    rgb = [int(h[i:i + 2], 16) / 255 for i in (0, 2, 4)]
    lin = [c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4 for c in rgb]
    return 0.2126 * lin[0] + 0.7152 * lin[1] + 0.0722 * lin[2]


def contrast(a, b):
    hi, lo = sorted((_luminance(a), _luminance(b)), reverse=True)
    return (hi + 0.05) / (lo + 0.05)


def test_kontrast_rechnet_wie_wcag():
    assert contrast("#000000", "#ffffff") == pytest.approx(21.0)
    assert contrast("#ffffff", "#ffffff") == pytest.approx(1.0)


@pytest.mark.parametrize("name", SkinManager(SRC_DIR).list_skins())
@pytest.mark.parametrize("key", ["text", "focus_border"])
def test_lesbar_auf_widget_hintergrund(name, key):
    mgr = SkinManager(SRC_DIR)
    assert mgr.load(name)
    fg, bg = mgr.color(key), mgr.color("widget_bg")
    ratio = contrast(fg, bg)
    assert ratio >= _MIN, f"{name}: {key} {fg} auf widget_bg {bg} = {ratio:.2f}:1"


@pytest.mark.parametrize("name", SkinManager(SRC_DIR).list_skins())
def test_loop_zeiten_lesbar(qapp, keep, name):
    """Loop-In/-Out standen fest in dunkelgruen/rot, auf dunklen Skins kaum lesbar."""
    from unittest.mock import MagicMock

    from player_widget import LoopWidget
    mgr = SkinManager(SRC_DIR)
    assert mgr.load(name)
    widget = keep(LoopWidget(MagicMock()))
    widget.apply_skin(mgr)
    for label in (widget.label_loop_in, widget.label_loop_out):
        fg = re.search(r"color: (#\w{6})", label.styleSheet()).group(1)
        ratio = contrast(fg, mgr.color("widget_bg"))
        assert ratio >= _MIN, f"{name}: {fg} = {ratio:.2f}:1"


def test_loop_farben_bei_start_und_skin_wechsel():
    with open(os.path.join(SRC_DIR, "main.py"), encoding="utf-8") as f:
        assert f.read().count("self.loop_widget.apply_skin(self.skin_mgr)") == 2


# --- Icons auf Knoepfen und Pfeil-Flaechen (intern#313) ----------------------
# Mindestwert 3:1 nach WCAG 1.4.11 fuer Bedienelemente und Grafiken.
_MIN_ICON = 3.0
_ARROW_RULES = ["QPushButton", "QSpinBox::up-button", "QSpinBox::down-button",
                "QComboBox::drop-down", "QTabBar QToolButton"]
_OFF = 'QPushButton:!checked[checkable="true"]'


def _rule_background(qss, selector):
    """Flaechenfarbe der Regel, in deren Selektorliste `selector` steht."""
    qss = re.sub(r"/\*.*?\*/", "", qss, flags=re.S)
    for selectors, body in re.findall(r"([^{}]+)\{([^{}]*)\}", qss):
        if selector in [s.strip() for s in selectors.split(",")]:
            m = re.search(r"background(?:-color)?:\s*(#\w{6})", body)
            if m:
                return m.group(1)
    pytest.fail(f"keine Flaechenfarbe fuer {selector}")


@pytest.mark.parametrize("name", SkinManager(SRC_DIR).list_skins())
@pytest.mark.parametrize("selector", _ARROW_RULES)
def test_icon_auf_knopf_und_pfeilflaeche(name, selector):
    mgr = SkinManager(SRC_DIR)
    assert mgr.load(name)
    fg, bg = mgr.color("icon_color"), _rule_background(mgr.get_stylesheet(), selector)
    ratio = contrast(fg, bg)
    assert ratio >= _MIN_ICON, f"{name}: icon_color {fg} auf {selector} {bg} = {ratio:.2f}:1"


@pytest.mark.parametrize("name", SkinManager(SRC_DIR).list_skins())
@pytest.mark.parametrize("selector", [_OFF, _OFF + ":hover"])
def test_icon_auf_ausgeschaltetem_umschalter(name, selector):
    mgr = SkinManager(SRC_DIR)
    assert mgr.load(name)
    fg, bg = mgr.color("text"), _rule_background(mgr.get_stylesheet(), selector)
    ratio = contrast(fg, bg)
    assert ratio >= _MIN_ICON, f"{name}: text {fg} auf {selector} {bg} = {ratio:.2f}:1"


@pytest.mark.parametrize("name", SkinManager(SRC_DIR).list_skins())
def test_toggle_icon_farbe_je_zustand(qapp, name):
    from PySide6.QtGui import QIcon

    from ui_helpers import toggle_icon
    mgr = SkinManager(SRC_DIR)
    assert mgr.load(name)
    icon = toggle_icon(mgr, "pencil.svg")
    for state, key in ((QIcon.State.Off, "text"), (QIcon.State.On, "icon_color")):
        image = icon.pixmap(36, 36, QIcon.Mode.Normal, state).toImage()
        solid = {image.pixelColor(x, y).name() for x in range(image.width())
                 for y in range(image.height()) if image.pixelColor(x, y).alpha() == 255}
        assert solid == {mgr.color(key).lower()}, (name, key, solid)


def test_toggle_icon_ohne_skin_leer(qapp):
    from ui_helpers import toggle_icon
    assert toggle_icon(None, "pencil.svg").isNull()


def test_getoentes_icon_fuellt_die_flaeche_bei_skalierung():
    """Bei 150 % Anzeige lag das Icon verkleinert in der linken oberen Ecke.
    Eigener Prozess: der Skalierungsfaktor gilt nur beim Start von Qt."""
    import subprocess
    import sys
    code = (
        "import sys; sys.path.insert(0, sys.argv[1])\n"
        "from PySide6.QtGui import QIcon, QRegion, QBitmap\n"
        "from PySide6.QtWidgets import QApplication\n"
        "app = QApplication([])\n"
        "from skin_manager import SkinManager\n"
        "from ui_helpers import tinted_icon\n"
        "m = SkinManager(sys.argv[1]); m.load('default')\n"
        "def box(icon):\n"
        "    pm = icon.pixmap(36, 36)\n"
        "    r = QRegion(QBitmap.fromImage(pm.toImage().createAlphaMask())).boundingRect()\n"
        "    return [round(v / pm.width(), 2) for v in r.getRect()]\n"
        "a = box(QIcon(m.icon_dir + '/pencil.svg')); b = box(tinted_icon(m, 'pencil.svg', 'text'))\n"
        "assert all(abs(x - y) <= 0.06 for x, y in zip(a, b)), (a, b)\n")
    env = {**os.environ, "QT_SCALE_FACTOR": "1.5", "QT_QPA_PLATFORM": "offscreen"}
    run = subprocess.run([sys.executable, "-c", code, SRC_DIR], env=env,
                         capture_output=True, text=True, timeout=60)
    assert run.returncode == 0, run.stderr[-800:]
