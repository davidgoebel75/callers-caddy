"""Werte-Liste der Filterspalte im Sequenzen-Widget (intern#186).

Zeigt Werte mit Anzahl ("Easy (412)") und meldet die gewaehlte Menge. Ein Klick
irgendwo in die Zeile waehlt den Wert oder nimmt ihn wieder heraus. Leere Wahl =
kein Filter.

- Mehrfach (Schwierigkeit, Tags): Haken je Wert.
- single=True (Typ): ohne Haken, der gewaehlte Wert ist markiert wie in einer
  Liste; ein Klick auf ihn hebt die Wahl auf.
- keep_all=True (Schwierigkeit): alle Werte bleiben stehen, die ohne Treffer
  grau mit (0). Hat nur noch einer Treffer, traegt er einen halben Haken (ohne
  die Wahl zu aendern: es gibt dann ohnehin nur ihn). Ein Klick waehlt ihn
  wirklich (voller Haken), der naechste hebt die Wahl auf (Review #224).
Sonst erscheinen Werte mit Anzahl 0 nur, solange sie gewaehlt sind: Man sieht,
was es unter den uebrigen Filtern gibt, und kommt trotzdem aus einer Wahl heraus.
"""
from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import QAbstractItemView, QListWidget, QListWidgetItem


class ValueList(QListWidget):
    """Liste von Filterwerten mit Anzahl; `changed` nach jeder Aenderung der Wahl
    durch den Nutzer (nicht bei set_values/set_selected)."""

    changed = Signal()

    def __init__(self, single=False, keep_all=False, parent=None):
        super().__init__(parent)
        self._single = single
        self._keep_all = keep_all
        self._selected = []          # Wahl-Reihenfolge
        self._implied = None         # keep_all: einziger Wert mit Treffern
        # single: Qt markiert die Zeile beim Klick, _on_item_clicked gleicht ab.
        # Ohne Fokus kein Wechsel per Pfeiltaste an der Wahl vorbei.
        self.setSelectionMode(QAbstractItemView.SingleSelection if single
                              else QAbstractItemView.NoSelection)
        self.setFocusPolicy(Qt.NoFocus)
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
            value = item.data(Qt.UserRole)
            if self._single:
                item.setSelected(value in self._selected)
            else:
                if value in self._selected:
                    state = Qt.Checked
                elif not self._selected and value == self._implied:
                    state = Qt.PartiallyChecked
                else:
                    state = Qt.Unchecked
                item.setCheckState(state)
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

    def set_values(self, values, counts=None):
        """Fuellt die Liste neu. values: Reihenfolge der Anzeige. counts:
        {wert: anzahl} oder None (ohne Anzahl, alle Werte sichtbar). Behaelt
        Wahl und Scroll."""
        scroll = self.verticalScrollBar().value()
        n = (lambda v: counts.get(v, 0)) if counts is not None else (lambda v: 1)
        shown = [v for v in values
                 if self._keep_all or n(v) > 0 or v in self._selected]
        shown += [v for v in self._selected if v not in shown]
        hits = [v for v in shown if n(v) > 0]
        self._implied = hits[0] if self._keep_all and len(hits) == 1 else None
        self.blockSignals(True)
        self.clear()
        for v in shown:
            text = f"{v} ({n(v)})" if counts is not None else v
            item = QListWidgetItem(text)
            item.setToolTip(text)
            item.setData(Qt.UserRole, v)
            if n(v) == 0 and v not in self._selected:
                item.setFlags(item.flags() & ~Qt.ItemIsEnabled)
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
