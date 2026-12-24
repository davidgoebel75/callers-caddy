"""PROTOTYP, Wegwerf-Code: eigene Titelleiste fuer ein Dock.

Frage: Was geht verloren, wenn ein Dock Qts Titelleiste gegen eine eigene
tauscht (Abdocken, Windows-Rahmen, zweiter Monitor, Layout)?

Aktiv nur mit der Umgebungsvariable CC_DOCK_PROTO:
  voll    eigene Leiste immer. Abgedockt ist das Fenster dann rahmenlos.
  hybrid  eigene Leiste nur angedockt, abgedockt der native Windows-Rahmen.
"""
import os

from PySide6.QtCore import QEvent, QPoint, QSize, Qt, QTimer
from PySide6.QtGui import QColor, QFontMetrics, QGuiApplication, QIcon, QPainter, QPainterPath
from PySide6.QtWidgets import QDockWidget, QHBoxLayout, QToolButton, QWidget

from ui_helpers import tinted_icon

MODES = ("voll", "hybrid")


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


def install(dock, skin_mgr, mode, on_options=None):
    """Haengt die Prototyp-Leiste an `dock`."""
    bar = DockTitleBar(dock, skin_mgr, on_options)
    dock.setTitleBarWidget(bar)
    if mode != "hybrid":
        return bar

    def sync():
        # Nie mitten im Ziehen tauschen: Qt haelt die Leiste als Mausziel.
        if QGuiApplication.mouseButtons() != Qt.NoButton:
            QTimer.singleShot(50, bar, sync)
            return
        want = None if dock.isFloating() else bar
        if dock.titleBarWidget() is want:
            return
        geometry = dock.geometry()
        dock.setTitleBarWidget(want)   # Qt setzt dabei den Fensterrahmen selbst neu
        bar.setVisible(want is not None)
        if want is None:
            # Qt rechnet nach dem Tausch noch mit Rahmenbreite 0 und lernt die
            # echte erst bei einer Groessenaenderung. Darum einmal 1 px anstossen
            # und dann richtig setzen, sonst springt der Inhalt um den Rahmen.
            def settle(rect):
                if dock.isFloating() and dock.titleBarWidget() is None:
                    dock.setGeometry(rect)
            settle(geometry.adjusted(0, 0, 0, 1))
            QTimer.singleShot(0, bar, lambda: settle(geometry))

    dock.topLevelChanged.connect(lambda _f: QTimer.singleShot(0, bar, sync))
    return bar


def install_from_env(dock, skin_mgr, on_options=None):
    mode = os.environ.get("CC_DOCK_PROTO", "").strip().lower()
    return install(dock, skin_mgr, mode, on_options) if mode in MODES else None
