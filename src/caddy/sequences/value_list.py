"""Werte-Liste der Filterspalte im Sequenzen-Widget (intern#186).

Zeigt Werte mit Anzahl ("Easy (412)") und einem Haken je Wert und meldet die
gewaehlte Menge (Typ, Schwierigkeit, Tags). Ein Klick irgendwo in die Zeile
setzt oder nimmt den Haken; single=True laesst nur einen Wert zu (Typ). Leere Wahl = kein Filter. Werte mit Anzahl 0 erscheinen nur, solange sie gewaehlt
sind: Man sieht, was es unter den uebrigen Filtern gibt, und kommt trotzdem aus
einer Wahl wieder heraus.
"""
from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import QAbstractItemView, QListWidget, QListWidgetItem

class ValueList(QListWidget):
    """Liste von Filterwerten mit Anzahl; `changed` nach jeder Aenderung der Wahl
    durch den Nutzer (nicht bei set_values/set_selected)."""

    changed = Signal()

    def __init__(self, single=False, parent=None):
        super().__init__(parent)
        self._single = single
        self._selected = []          # Wahl-Reihenfolge
        self.setSelectionMode(QAbstractItemView.NoSelection)
        self.setVerticalScrollMode(QAbstractItemView.ScrollPerPixel)
        # lange Typnamen: abkuerzen statt waagerecht scrollen (Tooltip zeigt alles)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.setTextElideMode(Qt.ElideRight)
        self.fit_rows = 0             # >0: Hoehe passt sich bis zu so vielen Zeilen an
        # Ohne ItemIsUserCheckable schaltet die Liste nicht selbst um: Der Haken
        # wird gezeichnet (CheckStateRole), umgeschaltet wird nur hier, auch beim
        # Klick auf den Text.
        self.itemClicked.connect(self._on_item_clicked)

    # ---- Wahl ----

    def selected(self) -> list:
        return list(self._selected)

    def set_selected(self, values):
        """Setzt die Wahl ohne `changed`. Werte ausserhalb der Liste bleiben
        gewaehlt und erscheinen beim naechsten set_values mit Anzahl 0."""
        self._selected = list(dict.fromkeys(values))
        self._sync_marks()

    def _sync_marks(self):
        self.blockSignals(True)
        for i in range(self.count()):
            item = self.item(i)
            on = item.data(Qt.UserRole) in self._selected
            item.setCheckState(Qt.Checked if on else Qt.Unchecked)
        self.blockSignals(False)

    def _on_item_clicked(self, item):
        value = item.data(Qt.UserRole)
        if value in self._selected:
            self._selected.remove(value)
        elif self._single:
            self._selected = [value]
        else:
            self._selected.append(value)
        self._sync_marks()
        self.changed.emit()

    # ---- Inhalt ----

    def set_values(self, values, counts=None, labels=None):
        """Fuellt die Liste neu. values: Reihenfolge der Anzeige. counts:
        {wert: anzahl} oder None (ohne Anzahl, alle Werte sichtbar). labels:
        {wert: anzeigetext}, sonst der Wert selbst. Behaelt Wahl und Scroll."""
        scroll = self.verticalScrollBar().value()
        shown = [v for v in values
                 if counts is None or counts.get(v, 0) > 0 or v in self._selected]
        shown += [v for v in self._selected if v not in shown]
        self.blockSignals(True)
        self.clear()
        for v in shown:
            text = (labels or {}).get(v, v)
            if counts is not None:
                text = f"{text} ({counts.get(v, 0)})"
            item = QListWidgetItem(text)
            item.setToolTip(text)
            item.setData(Qt.UserRole, v)
            self.addItem(item)
        self.blockSignals(False)
        self._sync_marks()
        self.verticalScrollBar().setValue(scroll)
        if self.fit_rows:
            rows = min(self.fit_rows, max(1, self.count()))
            self.setFixedHeight(rows * self.sizeHintForRow(0) + 2 * self.frameWidth() + 2
                                if self.count() else self.fontMetrics().height() + 8)

    def values(self) -> list:
        return [self.item(i).data(Qt.UserRole) for i in range(self.count())]
