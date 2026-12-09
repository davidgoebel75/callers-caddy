"""Sequenz anlegen und bearbeiten aus dem Sequenzen-Fenster (intern#215).

Support-Fall: Eine Nutzerin fand keinen Weg, eine eigene Sequenz anzulegen.
Unten links vor "Loeschen" stehen jetzt "Neue Sequenz anlegen" und "Sequenz
bearbeiten" (nur bei genau einer Markierung), im Rechtsklick direkt ueber
"Diese Sequenz loeschen" dieselben Einstiege. Anlegen gibt es auch auf leerer
Stelle bzw. in leerer Liste.

Die Verdrahtung in main.py fuehrt beide auf _on_sequence_editor; nach dem
Speichern einer bearbeiteten Sequenz bleibt sie markiert (vorher sprang das
Detail auf die erste Sequenz der Liste).
"""
from types import SimpleNamespace

import pytest
from PySide6.QtCore import QCoreApplication, QEvent, QItemSelectionModel, Qt
from PySide6.QtWidgets import QMenu, QPushButton, QTableWidget, QWidget

from i18n import _t


SINGER = "Singer (Corner progression)"


@pytest.fixture
def db(keep, tmp_path):
    from song_db import SongDatabase

    d = keep(SongDatabase(str(tmp_path / "t.db")))
    d.ids = [d.insert_sequence(["Circle Left", "Swing Thru"], seq_type=SINGER),
             d.insert_sequence(["Square Thru 4", "Allemande Left"], seq_type=SINGER)]
    d.recompute_sequence_max_to()
    return d


@pytest.fixture
def widget(keep, db):
    from sequences_widget import SequencesWidget

    w = keep(SequencesWidget(db))
    w.show_hidden_sequences()            # beide Sequenzen in der Liste
    w.aufrufe = []
    w.on_new_sequence = lambda: w.aufrufe.append("neu")
    w.on_edit_sequence = lambda seq_id: w.aufrufe.append(("edit", seq_id))
    return w


def _knopf(widget, key):
    return next(b for b in widget.findChildren(QPushButton) if b.text() == _t(key))


def _zeile(table, seq_id):
    return next(r for r in range(table.rowCount())
                if table.item(r, 0).data(Qt.UserRole) == seq_id)


def _markiere(table, rows):
    table.clearSelection()
    sel = table.selectionModel()
    for r in rows:
        sel.select(table.model().index(r, 0),
                   QItemSelectionModel.Select | QItemSelectionModel.Rows)


def _rechtsklick(table, monkeypatch, row=None, waehle=None):
    """Kontextmenue oeffnen (Zeile oder leere Stelle); liefert die Eintraege
    in Reihenfolge und loest optional den mit Text `waehle` aus."""
    import sequences_widget

    gesehen = []

    class _StummesMenue(QMenu):
        def exec(self, *_a):
            for act in self.actions():
                if act.isSeparator():
                    continue
                gesehen.append(act.text())
                if waehle and act.text() == waehle:
                    act.trigger()

    monkeypatch.setattr(sequences_widget, "QMenu", _StummesMenue)
    if row is None:
        pos = table.viewport().rect().bottomRight()   # unter der letzten Zeile
    else:
        pos = table.visualItemRect(table.item(row, 0)).center()
    table.customContextMenuRequested.emit(pos)
    return gesehen


# ----------------------------------------------------------- Knoepfe --

def test_schmal_rutschen_die_knopfgruppen_untereinander(widget):
    """Die zwei neuen Knoepfe machen die Knopfzeile breiter als die Schwelle
    zum Ueberlagern der Filterspalte; die Gruppen brechen deshalb selbst um."""
    m = widget.layout().contentsMargins()
    assert widget.dock_minimum_width() < widget._OVERLAY_BELOW
    widget.resize(widget.actions_row_width() + m.left() + m.right() + 40, 500)
    widget.show()                        # Umbruch haengt an resizeEvent
    assert widget._bar_actions.direction() == widget._bar_actions.Direction.LeftToRight
    for _ in range(3):                   # erst stehen bleiben, dann umbrechen
        widget.resize(widget.dock_minimum_width(), 500)
    assert widget._bar_actions.direction() == widget._bar_actions.Direction.TopToBottom
    for knopf in (widget._btn_new_seq, widget._btn_edit_seq, widget._btn_delete_seq):
        assert knopf.geometry().right() <= widget.width()   # nichts abgeschnitten

def test_knoepfe_stehen_direkt_vor_loeschen(widget):
    bar = widget._bar_edit               # zweite Knopfgruppe (bricht notfalls um)
    texte = [bar.itemAt(i).widget().text() for i in range(bar.count())
             if bar.itemAt(i).widget() is not None]
    i = texte.index(_t("btn_delete_sequence"))
    assert texte[i - 2:i] == [_t("btn_new_sequence"), _t("btn_edit_sequence")]


def test_neu_ruft_den_editor_leer(widget):
    neu = _knopf(widget, "btn_new_sequence")
    assert neu.isEnabled()               # auch ohne Markierung
    neu.click()
    assert widget.aufrufe == ["neu"]


def test_bearbeiten_nur_bei_genau_einer_markierung(widget, db):
    table = widget.findChild(QTableWidget)
    edit = _knopf(widget, "btn_edit_sequence")
    _markiere(table, [])
    assert not edit.isEnabled()
    _markiere(table, [0, 1])
    assert not edit.isEnabled()
    row = _zeile(table, db.ids[1])
    _markiere(table, [row])
    assert edit.isEnabled()
    edit.click()
    assert widget.aufrufe == [("edit", db.ids[1])]


# ------------------------------------------------------- Rechtsklick --

def test_rechtsklick_auf_zeile_neu_bearbeiten_loeschen(widget, db, monkeypatch):
    table = widget.findChild(QTableWidget)
    row = _zeile(table, db.ids[0])
    _markiere(table, [row])
    gesehen = _rechtsklick(table, monkeypatch, row=row,
                           waehle=_t("ctx_edit_sequence"))
    assert gesehen[-3:] == [_t("ctx_new_sequence"), _t("ctx_edit_sequence"),
                            _t("ctx_delete_sequence")]
    assert widget.aufrufe == [("edit", db.ids[0])]


def test_rechtsklick_bei_mehreren_ohne_bearbeiten(widget, db, monkeypatch):
    table = widget.findChild(QTableWidget)
    _markiere(table, [0, 1])
    gesehen = _rechtsklick(table, monkeypatch, row=0)
    assert _t("ctx_new_sequence") in gesehen
    assert _t("ctx_edit_sequence") not in gesehen


def test_rechtsklick_auf_leere_stelle_bietet_anlegen(widget, monkeypatch):
    table = widget.findChild(QTableWidget)
    widget.resize(600, 600)
    gesehen = _rechtsklick(table, monkeypatch, waehle=_t("ctx_new_sequence"))
    assert _t("ctx_new_sequence") in gesehen
    assert _t("ctx_edit_sequence") not in gesehen
    assert widget.aufrufe == ["neu"]


def test_rechtsklick_in_leerer_liste_bietet_anlegen(keep, tmp_path, monkeypatch):
    from song_db import SongDatabase
    from sequences_widget import SequencesWidget

    leer = keep(SongDatabase(str(tmp_path / "leer.db")))
    w = keep(SequencesWidget(leer))
    w.on_new_sequence = lambda: None
    table = w.findChild(QTableWidget)
    assert table.rowCount() == 0
    assert _t("ctx_new_sequence") in _rechtsklick(table, monkeypatch)


# ------------------------------------------------- Verdrahtung main --

def test_main_verdrahtet_beide_einstiege(quelltext):
    import main

    src = quelltext(main.P29MainWindow)
    for zeile in ("self.sequences_widget.on_new_sequence = self._on_sequence_editor",
                  "self.sequences_widget.on_edit_sequence = self._on_sequence_editor"):
        assert quelltext.code(zeile) in src


def test_nach_bearbeiten_bleibt_die_sequenz_markiert(keep, db, monkeypatch):
    """Echte _on_sequence_editor an einem Stellvertreter-Fenster; der Dialog
    speichert in exec() wie _on_save beim Bearbeiten."""
    import main

    class _Dialog(main.SequenceEditorDialog):
        def exec(self):
            self._on_saved(self._seq_id, False)
            return 0

    monkeypatch.setattr(main, "SequenceEditorDialog", _Dialog)
    log = []

    class _Haupt(QWidget):
        _on_sequence_editor = main.P29MainWindow._on_sequence_editor

    win = keep(_Haupt())
    win.db = db
    win.dock_sequences = SimpleNamespace(raise_=lambda: None)
    win.sequences_widget = SimpleNamespace(
        _do_remapping=lambda: None,
        get_filtered_seq_ids=lambda: list(db.ids),
        get_current_seq_idx=lambda: 0,
        keeps_hidden_shown=True,
        select_sequence=lambda seq_id: log.append(("select", seq_id)))
    win.sequence_view_widget = SimpleNamespace(
        set_sequence=lambda *_a: log.append("set"),
        restore_shown=lambda *_a, **_k: None)

    win._on_sequence_editor(db.ids[1])
    QCoreApplication.sendPostedEvents(None, QEvent.DeferredDelete)
    assert log == [("select", db.ids[1])]
