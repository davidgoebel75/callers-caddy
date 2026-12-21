"""Reiterleisten der gestapelten Docks: kein weisser Streifen neben den Reitern.

Ohne eigene Regel fuer QTabBar zeichnet Qt neben den Reitern die Grundleiste in
der Windows-Palette (weiss), auch in dunklen Skins. Jeder Skin macht die Leiste
darum durchsichtig; sichtbar ist dann der Fensterhintergrund.
"""
import os
import re

import pytest

SRC_SKINS = os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(__file__))),
                         "src", "skins")
SKINS = sorted(d for d in os.listdir(SRC_SKINS)
               if os.path.isfile(os.path.join(SRC_SKINS, d, "skin.qss")))
assert SKINS, f"keine Skins unter {SRC_SKINS}"   # sonst liefe der Test still mit 0 Faellen


@pytest.mark.parametrize("skin", SKINS)
def test_reiterleiste_durchsichtig(skin):
    with open(os.path.join(SRC_SKINS, skin, "skin.qss"), encoding="utf-8") as f:
        qss = f.read()
    m = re.search(r"(?m)^QTabBar\s*\{([^}]*)\}", qss)
    assert m, f"{skin}: keine Regel fuer QTabBar"
    assert re.search(r"background(-color)?\s*:\s*transparent", m.group(1)), skin


@pytest.mark.parametrize("skin", SKINS)
def test_scroll_pfeile_in_skin_farben(qapp, keep, tmp_path, skin):
    """Qt zeichnet die Pfeile sonst in der Windows-Palette (schwarz auf dunkel).
    Prueft am gerenderten Knopf, damit ein Qt-Update mit anderem Aufbau auffaellt."""
    from PySide6.QtGui import QColor
    from PySide6.QtWidgets import QTabWidget, QToolButton, QWidget
    with open(os.path.join(SRC_SKINS, skin, "skin.qss"), encoding="utf-8-sig") as f:
        qss = f.read()
    for name in ("arrow-w", "arrow-e"):       # Pfeil-Ersatz: gruene Flaeche
        (tmp_path / f"{name}.svg").write_text(
            '<svg xmlns="http://www.w3.org/2000/svg" width="24" height="24">'
            '<rect width="24" height="24" fill="#00ff00"/></svg>', encoding="utf-8")
    rules = "\n".join(re.findall(r"(?ms)^QTabBar QToolButton.*?^\}", qss))
    rules = rules.replace("{{icon_path}}", tmp_path.as_posix())
    rules = re.sub(r"\{\{\w+\}\}", "#ff0000", rules)

    tabs = keep(QTabWidget())
    tabs.setStyleSheet(rules)
    for i in range(12):
        tabs.addTab(QWidget(), f"Reiter {i}")
    tabs.resize(250, 60)
    tabs.show()
    tabs.setCurrentIndex(6)
    qapp.processEvents()
    for name in ("ScrollLeftButton", "ScrollRightButton"):
        button = tabs.tabBar().findChild(QToolButton, name)
        assert button is not None and button.isVisible(), name
        image = button.grab().toImage()
        center = image.pixelColor(image.width() // 2, image.height() // 2)
        assert center == QColor("#00ff00"), (skin, name, center.name())
