"""Werte-Liste der Filterspalte im Sequenzen-Widget (intern#186).

Zeigt Werte mit Anzahl ("Easy (412)") und meldet die gewaehlte Menge. Zwei Arten:
- CHECK: Haken je Wert (Schwierigkeit, Tags, gewaehlte Enthaelt-Figuren).
- SELECT: Auswahl wie in einer Liste, Klick waehlt einen Wert, Strg-Klick
  mehrere (Typ).
Leere Wahl = kein Filter. Werte mit Anzahl 0 erscheinen nur, solange sie gewaehlt
sind: Man sieht, was es unter den uebrigen Filtern gibt, und kommt trotzdem aus
einer Wahl wieder heraus.
"""
from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import QAbstractItemView, QListWidget, QListWidgetItem

CHECK = "check"
SELECT = "select"


class ValueList(QListWidget):
    """Liste von Filterwerten mit Anzahl; `changed` nach jeder Aenderung der Wahl
    durch den Nutzer (nicht bei set_values/set_selected)."""

    changed = Signal()

    def __init__(self, mode=CHECK, parent=None):
        super().__init__(parent)
        self._mode = mode
        self._selected = []          # Wahl-Reihenfolge (Enthaelt braucht sie)
        self._filling = False
        self.setSelectionMode(QAbstractItemView.ExtendedSelection if mode == SELECT
                              else QAbstractItemView.NoSelection)
        self.setVerticalScrollMode(QAbstractItemView.ScrollPerPixel)
        # lange Typnamen: abkuerzen statt waagerecht scrollen (Tooltip zeigt alles)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.setTextElideMode(Qt.ElideRight)
        self.fit_rows = 0             # >0: Hoehe passt sich bis zu so vielen Zeilen an
        if mode == SELECT:
            self.itemSelectionChanged.connect(self._on_selection)
        else:
            self.itemChanged.connect(self._on_item_changed)

    # ---- Wahl ----

    def selected(self) -> list:
        return list(self._selected)

    def set_selected(self, values):
        """Setzt die Wahl ohne `changed`. Werte ausserhalb der Liste bleiben
        gewaehlt und erscheinen beim naechsten set_values mit Anzahl 0."""
        self._selected = list(dict.fromkeys(values))
        self._sync_marks()

    def _sync_marks(self):
        self._filling = True
        self.blockSignals(True)
        for i in range(self.count()):
            item = self.item(i)
            on = item.data(Qt.UserRole) in self._selected
            if self._mode == SELECT:
                item.setSelected(on)
            else:
                item.setCheckState(Qt.Checked if on else Qt.Unchecked)
        self.blockSignals(False)
        self._filling = False

    def _on_selection(self):
        if self._filling:
            return
        now = [it.data(Qt.UserRole) for it in self.selectedItems()]
        self._selected = [v for v in self._selected if v in now] + [
            v for v in now if v not in self._selected]
        self.changed.emit()

    def _on_item_changed(self, item):
        if self._filling:
            return
        value = item.data(Qt.UserRole)
        if item.checkState() == Qt.Checked:
            if value not in self._selected:
                self._selected.append(value)
        elif value in self._selected:
            self._selected.remove(value)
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
        self._filling = True
        self.blockSignals(True)
        self.clear()
        for v in shown:
            text = (labels or {}).get(v, v)
            if counts is not None:
                text = f"{text} ({counts.get(v, 0)})"
            item = QListWidgetItem(text)
            item.setToolTip(text)
            item.setData(Qt.UserRole, v)
            if self._mode == CHECK:
                item.setFlags(item.flags() | Qt.ItemIsUserCheckable)
            self.addItem(item)
        self.blockSignals(False)
        self._filling = False
        self._sync_marks()
        self.verticalScrollBar().setValue(scroll)
        if self.fit_rows:
            rows = min(self.fit_rows, max(1, self.count()))
            self.setFixedHeight(rows * self.sizeHintForRow(0) + 2 * self.frameWidth() + 2
                                if self.count() else self.fontMetrics().height() + 8)

    def values(self) -> list:
        return [self.item(i).data(Qt.UserRole) for i in range(self.count())]
