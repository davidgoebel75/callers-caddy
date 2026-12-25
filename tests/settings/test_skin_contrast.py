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
