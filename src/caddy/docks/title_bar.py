"""Eigene Titelleiste fuer Docks, je Skin zuschaltbar (skin.json: dock_titlebar).

Nur angedockt und eingeblendet. Abgedockt bekommt das Dock Qts Leiste und damit den nativen
Windows-Rahmen (BL-204: freie Docks sind normale Fenster). Die App zeichnet
einen geraden Balken; eine andere Form bringt der Skin als dock_title.svg mit
(Aufbau: docs/17_theming_icons.md).
"""
import os

from PySide6.QtCore import QByteArray, QEvent, QRectF, QSize, Qt, QTimer
from PySide6.QtGui import QColor, QFontMetrics, QGuiApplication, QIcon, QPainter
from PySide6.QtSvg import QSvgRenderer
from PySide6.QtWidgets import QDockWidget, QHBoxLayout, QToolButton, QWidget
from shiboken6 import isValid

from i18n import _t

_SHAPE_FILE = "dock_title.svg"
_PLAIN_HEIGHT = 26
_BUTTON = 22
_MAX_HEIGHT = 60   # z. B. ein versehentlich abgelegtes 512er-Icon


class DockTitleBar(QWidget):
    """Balken mit Titel und Knoepfen.

    Mausereignisse bleiben unbehandelt: Qt zieht das Dock dann selbst und
    dockt per Doppelklick um."""

    def __init__(self, dock, skin_mgr):
        super().__init__(dock)
        self._dock, self._skin_mgr = dock, skin_mgr
        self._enabled = False
        self._dragged = False
        self._lay = QHBoxLayout(self)
        self._lay.setSpacing(2)
        self._lay.addStretch(1)
        self.btn_float = self._button(
            "dock_title_float", lambda: dock.setFloating(not dock.isFloating()))
        self.btn_close = self._button("dock_title_close", dock.close)
        dock.windowTitleChanged.connect(lambda _title: self._fit())
        dock.featuresChanged.connect(lambda _features: self._fit())
        self._load_skin()

    def _button(self, text_key, slot):
        b = QToolButton(self)
        b.setAutoRaise(True)
        b.setFocusPolicy(Qt.NoFocus)
        b.setFixedSize(_BUTTON, _BUTTON)
        b.setIconSize(QSize(14, 14))
        b.setToolTip(_t(text_key))
        b.setAccessibleName(_t(text_key))
        b.clicked.connect(lambda _checked=False: slot())
        self._lay.addWidget(b)
        return b

    # --- Aussehen ----------------------------------------------------------

    def _load_skin(self):
        skin = self._skin_mgr
        for b, name in ((self.btn_float, "float.svg"), (self.btn_close, "close.svg")):
            b.setIcon(QIcon(os.path.join(skin.icon_dir, name)))
        self._color = skin.color(f"{self._dock.objectName()}_title", skin.color("title_bg"))
        self._text_color = skin.color("dock_title_text", skin.color("title_text"))
        self._shape = self._box = None   # QSvgRenderer + viewBox, None = gerader Balken
        self._height = _PLAIN_HEIGHT
        self._insets = (8, 0, 4, 0)      # Raender des Titelbereichs: l, o, r, u
        svg = skin.skin_svg(_SHAPE_FILE)
        if svg:
            shape = QSvgRenderer(QByteArray(
                svg.replace("{{title_color}}", self._color).encode("utf-8")))
            if shape.isValid() and _BUTTON <= shape.viewBoxF().height() <= _MAX_HEIGHT:
                self._use_shape(shape)
            else:
                print(f"[Skin] {_SHAPE_FILE} nicht lesbar oder nicht {_BUTTON} bis "
                      f"{_MAX_HEIGHT} hoch, gerader Balken stattdessen")
        left, top, right, bottom = self._insets
        self._lay.setContentsMargins(left, top, right, bottom)
        self.updateGeometry()
        self._fit()

    def _use_shape(self, shape):
        box = shape.viewBoxF()
        self._shape, self._box, self._height = shape, box, round(box.height())
        if shape.elementExists("text"):
            text = shape.boundsOnElement("text")
            self._insets = tuple(round(v) for v in (
                text.left() - box.left(), text.top() - box.top(),
                box.right() - text.right(), box.bottom() - text.bottom()))

    def _title_font(self):
        font = self.font()
        font.setBold(True)
        return font

    def _fit(self):
        """Schmales Dock: Abdocken-Knopf weglassen, damit der Titel lesbar bleibt
        (Abdocken geht weiter per Doppelklick und Ziehen)."""
        features = self._dock.features()
        left, _top, right, _bottom = self._insets
        button_room = _BUTTON + self._lay.spacing()
        room = self.width() - left - right
        closable = bool(features & QDockWidget.DockWidgetClosable)
        room -= button_room * closable
        title = QFontMetrics(self._title_font()).horizontalAdvance(self._dock.windowTitle())
        floatable = bool(features & QDockWidget.DockWidgetFloatable) and room - title >= button_room
        room -= button_room * floatable
        self.btn_close.setVisible(closable)
        self.btn_float.setVisible(floatable)
        self._text_room = max(0, room)
        self.update()

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self._fit()

    def sizeHint(self):
        return QSize(120, self._height)

    def minimumSizeHint(self):
        return QSize(60, self._height)

    def paintEvent(self, _event):
        p = QPainter(self)
        if self._shape is None:
            p.fillRect(self.rect(), QColor(self._color))
        else:
            self._paint_shape(p)
        left, top, _right, bottom = self._insets
        p.setPen(QColor(self._text_color))
        p.setFont(self._title_font())
        p.drawText(left, top, self._text_room, self.height() - top - bottom,
                   Qt.AlignVCenter | Qt.AlignLeft,
                   p.fontMetrics().elidedText(
                       self._dock.windowTitle(), Qt.ElideRight, self._text_room))

    def _paint_shape(self, p):
        """Linke und rechte Haelfte der SVG unverzerrt, die Mitte gestreckt."""
        box, w, h = self._box, self.width(), self.height()
        half = int(min(box.width(), w) // 2)
        middle = QRectF(box.center().x() - 0.5, box.top(), 1, box.height())
        for target, source in (
                (QRectF(half, 0, w - 2 * half, h), middle),
                (QRectF(0, 0, half, h),
                 QRectF(box.left(), box.top(), half, box.height())),
                (QRectF(w - half, 0, half, h),
                 QRectF(box.right() - half, box.top(), half, box.height()))):
            if target.isEmpty():
                continue
            p.save()
            p.setClipRect(target)
            self._shape.setViewBox(source)
            self._shape.render(p, target)
            p.restore()

    # --- Wechsel eigene Leiste <-> Windows-Rahmen --------------------------

    def apply_skin(self):
        """Nach Skin-Wechsel: Aussehen und ob die Leiste ueberhaupt gilt."""
        self._load_skin()
        self._apply_enabled()

    def _apply_enabled(self):
        self._enabled = self._skin_mgr.color("dock_titlebar", "") == "on"
        self._dock.removeEventFilter(self)
        if self._enabled:   # andere Skins zahlen nichts fuer den Filter
            self._dock.installEventFilter(self)
        self.sync()

    def eventFilter(self, _watched, event):
        kind = event.type()
        if not isValid(self._dock):   # letzte Events beim Loeschen des Docks
            return False
        if kind == QEvent.HideToParent:
            # Sofort: Dockt danach jemand das ausgeblendete Dock ab, kennt Qt
            # sonst falsche Rahmenmasse, Groesse und Position verrutschen.
            # Schwebend nicht: Nach dem Ziehen blendet Qt selbst kurz aus und
            # baut das Fenster um, ein Tausch dabei laesst es rahmenlos zurueck.
            # Das erledigt der wartende Aufruf aus sync().
            if not self._dock.isFloating():
                self.sync()
        elif kind in (QEvent.Show, QEvent.ShowToParent):
            # Verzoegert, Qt baut gerade das Layout um. Faengt auch Umdocken per
            # addDockWidget() & Co. ab, das kein topLevelChanged meldet.
            QTimer.singleShot(0, self, self.sync)
        return False

    def sync(self):
        """Sofort tauschen, nicht verzoegert: Aufrufer setzen direkt nach
        setFloating() die Geometrie, und Regeln geben danach das Audio frei."""
        dock = self._dock
        shown_docked = not dock.isFloating() and not dock.isHidden()
        want = self if self._enabled and shown_docked else None
        if dock.titleBarWidget() is want:
            self._dragged = False
            return
        # Nie mitten im Ziehen tauschen: Qt haelt die Leiste als Mausziel.
        if QGuiApplication.mouseButtons() != Qt.NoButton:
            # Dieses Flag setzt Qt nur, solange es ein Dock mit der Maus zieht.
            self._dragged |= bool(dock.windowFlags() & Qt.X11BypassWindowManagerHint)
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
                if self._dragged:
                    # Gezogen wurde samt eigener Leiste: Der Windows-Rahmen kommt
                    # an ihre Stelle, aber nie ueber den oberen Bildrand.
                    top = max(geometry.y(), dock.screen().availableGeometry().top())
                    frame = dock.windowHandle().frameMargins().top()
                    dock.setGeometry(geometry.x(), top + frame,
                                     geometry.width(), geometry.height() - self._height)
        finally:
            self._dragged = False
            dock.blockSignals(blocked)


def install(dock, skin_mgr):
    """Bereitet die Leiste fuer `dock` vor; der Skin entscheidet, ob sie gilt."""
    bar = DockTitleBar(dock, skin_mgr)
    bar.hide()
    dock.topLevelChanged.connect(lambda _floating: bar.sync())
    bar._apply_enabled()
    return bar
