"""Eigene Titelleiste fuer Docks, je Skin zuschaltbar (skin.json: dock_titlebar).

Nur angedockt: Balken mit Bogen in Skin-Farben. Abgedockt bekommt das Dock Qts
Leiste und damit den nativen Windows-Rahmen (BL-204: freie Docks sind normale
Fenster). Skins ohne den Schluessel behalten immer Qts Leiste.
"""
import os

from PySide6.QtCore import QEvent, QPoint, QSize, Qt, QTimer
from PySide6.QtGui import QColor, QFontMetrics, QGuiApplication, QIcon, QPainter, QPainterPath
from PySide6.QtWidgets import QDockWidget, QHBoxLayout, QToolButton, QWidget

from ui_helpers import tinted_icon


class DockTitleBar(QWidget):
    """Balken mit rundem Bogen links, Titel und Knoepfen.

    Mausereignisse bleiben unbehandelt: Qt zieht das Dock dann selbst und
    dockt per Doppelklick um."""

    HEIGHT = 30

    def __init__(self, dock, skin_mgr, on_options=None):
        super().__init__(dock)
        self._dock, self._skin_mgr = dock, skin_mgr
        lay = QHBoxLayout(self)
        lay.setContentsMargins(0, 0, 6, 0)
        lay.setSpacing(2)
        lay.addStretch(1)
        self.btn_options = self._button(lambda: on_options(
            self.btn_options.mapToGlobal(QPoint(0, self.HEIGHT))))
        self._has_options = on_options is not None
        self._text_room = 0
        self.btn_float = self._button(
            lambda: dock.setFloating(not dock.isFloating()))
        self.btn_close = self._button(dock.close)
        for b in (self.btn_options, self.btn_float, self.btn_close):
            lay.addWidget(b)
        dock.windowTitleChanged.connect(lambda _t: self._fit())
        dock.featuresChanged.connect(lambda _f: self._fit())
        self._fit()
        self._load_icons()

    def _text_key(self):
        """Skins mit bunten Titelbalken haben eine eigene Textfarbe dafuer."""
        return "panel_text" if "panel_text" in self._skin_mgr.colors() else "title_text"

    def _title_font(self):
        font = self.font()
        font.setBold(True)
        return font

    def _fit(self):
        """Schmales Dock: erst Optionen, dann Abdocken weglassen, damit der Titel
        lesbar bleibt (Optionen per Rechtsklick, Abdocken per Doppelklick)."""
        features = self._dock.features()
        need = QFontMetrics(self._title_font()).horizontalAdvance(
            self._dock.windowTitle()) + 34
        room = self.width() - 6
        for b, wanted in (
                (self.btn_close, bool(features & QDockWidget.DockWidgetClosable)),
                (self.btn_float, bool(features & QDockWidget.DockWidgetFloatable)),
                (self.btn_options, self._has_options)):
            show = wanted and (b is self.btn_close or room - need >= 28)
            b.setVisible(show)
            room -= 28 * show
        self._text_room = room - 22
        self.update()

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self._fit()

    def _load_icons(self):
        # gear.svg ist fuer die Knopfflaeche eingefaerbt, hier liegt es auf title_bg
        self.btn_options.setIcon(tinted_icon(self._skin_mgr, "gear.svg", self._text_key()))
        for b, name in ((self.btn_float, "float.svg"), (self.btn_close, "close.svg")):
            b.setIcon(QIcon(os.path.join(self._skin_mgr.icon_dir, name)))

    def changeEvent(self, event):
        super().changeEvent(event)
        if event.type() == QEvent.StyleChange:   # Skin-Wechsel
            self._load_icons()
            self._fit()

    def _button(self, slot):
        b = QToolButton(self)
        b.setAutoRaise(True)
        b.setFocusPolicy(Qt.NoFocus)
        b.setFixedSize(26, 24)
        b.setIconSize(QSize(14, 14))
        b.clicked.connect(lambda _=False: slot())
        return b

    def sizeHint(self):
        return QSize(120, self.HEIGHT)

    def minimumSizeHint(self):
        return self.sizeHint()

    def paintEvent(self, _event):
        color = self._skin_mgr.color
        w, h, bar, r = self.width(), self.height(), self.height() - 8, 14
        # Bogen: Balken oben, links ein Fuss nach unten, innen ausgerundet
        path = QPainterPath()
        path.moveTo(0, h)
        path.lineTo(0, r)
        path.quadTo(0, 0, r, 0)
        path.lineTo(w, 0)
        path.lineTo(w, bar)
        path.lineTo(20, bar)
        path.quadTo(12, bar, 12, h)
        path.closeSubpath()
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.fillPath(path, QColor(color(
            f"{self._dock.objectName()}_title", color("title_bg"))))
        p.setPen(QColor(color(self._text_key())))
        p.setFont(self._title_font())
        room = self._text_room
        p.drawText(20, 0, room, bar, Qt.AlignVCenter | Qt.AlignLeft,
                   p.fontMetrics().elidedText(self._dock.windowTitle(), Qt.ElideRight, room))

    # --- Wechsel eigene Leiste <-> Windows-Rahmen --------------------------

    def apply_skin(self):
        """Nach Skin-Wechsel: Farben, Icons und ob die Leiste ueberhaupt gilt."""
        self._load_icons()
        self._fit()
        self.sync()

    def sync(self):
        """Sofort tauschen, nicht verzoegert: Aufrufer setzen direkt nach
        setFloating() die Geometrie, und Regeln geben danach das Audio frei."""
        dock = self._dock
        own = self._skin_mgr.color("dock_titlebar", "") == "elbow"
        want = self if own and not dock.isFloating() else None
        if dock.titleBarWidget() is want:
            return
        # Nie mitten im Ziehen tauschen: Qt haelt die Leiste als Mausziel.
        if QGuiApplication.mouseButtons() != Qt.NoButton:
            QTimer.singleShot(50, self, self.sync)
            return
        geometry = dock.geometry()
        # Qt versteckt und zeigt das Fenster beim Tausch kurz; das ist kein
        # Schliessen/Oeffnen, auf das jemand reagieren soll (visibilityChanged).
        blocked = dock.blockSignals(True)
        try:
            dock.setTitleBarWidget(want)
            self.setVisible(want is not None)
            if want is None and dock.isFloating() and dock.isVisible():
                # Qt rechnet noch mit Rahmenbreite 0 und lernt die echte erst
                # bei einer Groessenaenderung: 1 px anstossen, dann richtig.
                dock.setGeometry(geometry.adjusted(0, 0, 0, 1))
                dock.setGeometry(geometry)
        finally:
            dock.blockSignals(blocked)


def install(dock, skin_mgr, on_options=None):
    """Bereitet die Leiste fuer `dock` vor; der Skin entscheidet, ob sie gilt."""
    bar = DockTitleBar(dock, skin_mgr, on_options)
    bar.hide()
    dock.topLevelChanged.connect(lambda _floating: bar.sync())
    bar.sync()
    return bar
