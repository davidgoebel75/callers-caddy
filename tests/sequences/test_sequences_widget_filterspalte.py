"""Sequenzen-Widget nach Variante A (intern#186).

Filterspalte links (ein-/ausklappbar, bei schmalem Widget ueber der Liste),
Mehrfach-Filter mit Anzahl, Enthaelt ODER/UND, Aktionen nur mit Markierung,
Spalten Typ/Schwierigkeit sortierbar, Tooltip mit der ganzen Sequenz.
Entity-IDs aus src/reference_calls.json.
"""
from types import SimpleNamespace

import pytest
from PySide6.QtCore import QSettings, Qt
from PySide6.QtWidgets import QScrollArea, QTableWidget, QToolButton

from i18n import _t

SWING = "call_swing_thru"
SQUARE = "call_square_thru"
SINGER = "Singer (Corner progression)"
PATTER = "Patter"


@pytest.fixture
def db(tmp_path, keep):
    from song_db import SongDatabase

    d = keep(SongDatabase(str(tmp_path / "t.db")))
    d.set_call_text_figures("Swing Thru", [SWING], mapped_by="manual")
    d.set_call_text_figures("Square Thru 4", [SQUARE], mapped_by="manual")
    d.ids = {
        "swing": d.insert_sequence(["Swing Thru"], seq_type=SINGER, difficulty="Easy"),
        "square": d.insert_sequence(["Square Thru 4"], seq_type=SINGER, difficulty="Hard"),
        "beide": d.insert_sequence(["Swing Thru", "Square Thru 4"], seq_type=PATTER,
                                   difficulty="Medium"),
        # 20 Calls: laenger als field_1..15
        "lang": d.insert_sequence(["Swing Thru"] * 20, seq_type=PATTER, difficulty="Easy"),
    }
    d.recompute_sequence_max_to()
    return d


@pytest.fixture
def settings(tmp_path):
    return QSettings(str(tmp_path / "cc.ini"), QSettings.IniFormat)


@pytest.fixture
def widget(keep, db, settings):
    from sequences_widget import SequencesWidget

    w = keep(SequencesWidget(db, settings=settings))
    w.resize(900, 500)
    w.show()
    w.set_type_filter("")
    return w


def _ids(w):
    t = w.findChild(QTableWidget)
    return [t.item(r, 0).data(Qt.UserRole) for r in range(t.rowCount())]


def _pick(w, name):
    combo = w._combo_contains
    combo.setCurrentIndex(combo.findText(name))


# ---- Filter ----

def _click(lst, value):
    """Klick mitten in die Zeile (auf den Text, nicht den Haken)."""
    from PySide6.QtTest import QTest
    row = lst.values().index(value)
    rect = lst.visualItemRect(lst.item(row))
    QTest.mouseClick(lst.viewport(), Qt.LeftButton, pos=rect.center())


def test_typ_anzahl_unter_uebrigen_filtern(widget, db):
    _click(widget._list_type, PATTER)
    assert set(_ids(widget)) == {db.ids["beide"], db.ids["lang"]}
    widget.rule_set_difficulty("Hard")
    # Typ-Liste zaehlt unter den uebrigen Filtern: nur Singer hat "Hard"
    texte = [widget._list_type.item(i).text() for i in range(widget._list_type.count())]
    assert f"{SINGER} (1)" in texte
    assert PATTER in widget._list_type.values()          # gewaehlt, daher sichtbar
    assert f"{PATTER} (0)" in texte


def test_werte_ohne_treffer_verschwinden(widget):
    widget.rule_set_difficulty("Hard")
    widget.set_type_filter("")
    assert widget._list_type.values() == [SINGER]


def test_enthaelt_oder_und(widget, db):
    _pick(widget, "Swing Thru")
    _pick(widget, "Square Thru")
    assert widget.get_contains_filter_text() == "Swing Thru; Square Thru"
    assert set(_ids(widget)) == set(db.ids.values())     # ODER
    assert widget._contains_mode.isVisibleTo(widget)     # ab zwei Figuren
    widget._radio_all.click()                            # alle
    assert _ids(widget) == [db.ids["beide"]]
    widget._radio_any.click()
    assert len(_ids(widget)) == len(db.ids)


def _remove_buttons(w):
    rows = [w._contains_rows.itemAt(i).widget() for i in range(w._contains_rows.count())]
    return [r.findChild(QToolButton) for r in rows]


def test_enthaelt_x_entfernt_figur(widget, db):
    _pick(widget, "Swing Thru")
    assert not widget._contains_mode.isVisibleTo(widget)  # eine Figur: kein Umschalter
    _pick(widget, "Square Thru")
    _remove_buttons(widget)[0].click()
    assert widget.get_contains_filter_text() == "Square Thru"
    assert len(_remove_buttons(widget)) == 1
    assert set(_ids(widget)) == {db.ids["square"], db.ids["beide"]}


def test_enthaelt_per_text_mit_und(widget, db):
    widget.set_contains_filter("Swing Thru; Square Thru", all_=True)
    assert widget.contains_all()
    assert _ids(widget) == [db.ids["beide"]]
    widget.set_contains_filter("")
    assert widget.get_contains_filter_text() == ""


def test_enthaelt_zeigt_nur_figuren_bis_zum_limit(widget):
    combo = widget._combo_contains
    widget.set_limit_filter("Swing Thru")
    limit = widget.current_filter().limit
    tos = {}
    for name, _eid, to in widget._calls_for_current_bands(False):
        tos.setdefault(name, []).append(to)
    namen = {combo.itemText(i) for i in range(1, combo.count())}
    # jede angebotene Figur liegt (in mind. einem Programm) bis zum Limit ...
    assert all(any(t is None or t <= limit for t in tos[n]) for n in namen)
    # ... und Figuren, die nur dahinter liegen, fehlen
    dahinter = {n for n, ts in tos.items() if all(t is not None and t > limit for t in ts)}
    assert dahinter and not (dahinter & namen)


def test_reset_leert_alles(widget):
    _pick(widget, "Swing Thru")
    widget.rule_set_difficulty("Easy")
    widget.reset_filters()
    flt = widget.current_filter()
    assert not flt.contains and not flt.difficulties and not flt.types


# ---- Aktionen ----

def _markiere(w, *rows):
    from PySide6.QtCore import QItemSelectionModel
    table = w.findChild(QTableWidget)
    for r in rows:
        table.selectionModel().select(
            table.model().index(r, 0),
            QItemSelectionModel.Select | QItemSelectionModel.Rows)


def test_aktionen_nur_mit_markierung(widget):
    assert not widget._btn_delete_seq.isEnabled()
    assert not widget._btn_seq_to_notes.isEnabled()
    assert widget._btn_filter_to_notes.isEnabled()
    _markiere(widget, 0, 1)
    assert widget._btn_delete_seq.isEnabled()
    assert widget._label_selected.text() == _t("seq_selected_count", count=2)


def test_notiz_fuer_jede_markierte(widget):
    _markiere(widget, 0, 1)
    got = []
    widget.on_add_to_notes = got.append
    widget._btn_seq_to_notes.click()
    assert got == _ids(widget)[:2]


# ---- Filterspalte ----

def test_filterspalte_zuklappen_bleibt_gemerkt(widget, keep, db, settings):
    from sequences_widget import SequencesWidget

    assert widget._filter_panel.isVisible()
    assert not widget._filter_rail.isVisible()
    widget._btn_panel_collapse.click()
    assert not widget._filter_panel.isVisible()
    assert widget._filter_rail.isVisible()               # schmale Leiste bleibt
    w2 = keep(SequencesWidget(db, settings=settings))
    w2.show()
    assert not w2.filter_panel_open()
    assert not w2._filter_panel.isVisible()
    w2._btn_panel_expand.click()
    assert w2._filter_panel.isVisible()


def test_anzahl_aktiver_filter_in_kopf_und_leiste(widget):
    widget.rule_set_difficulty("Easy")
    _pick(widget, "Swing Thru")
    assert widget._label_filter_title.text() == _t("seq_filter_panel") + " (2)"
    assert widget._rail_count.text() == "2"
    reset = dict((id(lst), link) for lst, link in widget._value_resets)
    assert reset[id(widget._list_difficulty)].isVisibleTo(widget)
    assert not reset[id(widget._list_type)].isVisibleTo(widget)
    reset[id(widget._list_difficulty)].linkActivated.emit("#")
    assert widget._list_difficulty.selected() == []
    assert widget._rail_count.text() == "1"


def test_typ_nur_einer(widget):
    _click(widget._list_type, SINGER)
    _click(widget._list_type, PATTER)
    assert widget.current_filter().types == {PATTER}
    _click(widget._list_type, PATTER)                    # nochmal = alle
    assert widget.current_filter().types == frozenset()


def test_schwierigkeit_ganze_zeile_mehrfach(widget):
    _click(widget._list_difficulty, "Easy")
    _click(widget._list_difficulty, "Hard")
    assert widget.current_filter().difficulties == {"Easy", "Hard"}
    item = widget._list_difficulty.item(widget._list_difficulty.values().index("Easy"))
    assert item.checkState() == Qt.Checked
    _click(widget._list_difficulty, "Easy")
    assert widget.current_filter().difficulties == {"Hard"}


def test_alle_zuruecksetzen(widget):
    assert not widget._reset_all.isVisibleTo(widget)
    widget.rule_set_difficulty("Easy")
    _pick(widget, "Swing Thru")
    assert widget._reset_all.isVisibleTo(widget)
    widget._reset_all.linkActivated.emit("#")
    flt = widget.current_filter()
    assert not flt.contains and not flt.difficulties
    assert not widget._reset_all.isVisibleTo(widget)


def test_zoom_auswahl_in_25er_stufen(widget):
    combo = widget._combo_zoom
    assert [combo.itemData(i) for i in range(combo.count())] == [50, 75, 100, 125, 150, 175, 200]
    assert combo.currentData() == 100
    widget._on_zoom_in()                     # Strg+Mausrad
    assert combo.currentData() == 125
    combo.setCurrentIndex(combo.findData(75))
    assert widget._zoom_pct == 75
    widget.set_zoom(110)                     # alter INI-Wert
    assert widget._zoom_pct == 100 and combo.currentData() == 100


def test_enthaelt_per_tippen(widget, db):
    from PySide6.QtTest import QTest
    combo = widget._combo_contains
    combo.lineEdit().setFocus()
    QTest.keyClicks(combo.lineEdit(), "Square T")
    popup = combo.completer().popup()
    assert popup.isVisible()                 # Vorschlaege ohne Klick auf den leeren Eintrag
    popup.setCurrentIndex(popup.model().index(0, 0))
    QTest.keyClick(popup, Qt.Key_Return)
    assert widget.get_contains_filter_text() == "Square Thru"
    assert set(_ids(widget)) == {db.ids["square"], db.ids["beide"]}


def test_spalteninhalt_passt_in_die_breite(widget):
    """Lange Figurennamen im Limit duerfen die Spalte nicht verbreitern."""
    inner = widget._filter_panel.findChild(QScrollArea).widget()
    assert inner.minimumSizeHint().width() <= widget._PANEL_WIDTH


def test_schmal_liegt_die_spalte_ueber_der_liste(widget):
    table = widget.findChild(QTableWidget)
    widget.resize(900, 500)
    assert not widget.overlaying()
    assert table.geometry().x() >= widget._filter_panel.geometry().right()   # daneben
    widget.resize(450, 500)
    # die Spalte zaehlt nicht zur Mindestbreite (sonst bliebe sie >= 560)
    assert widget.width() < widget._OVERLAY_BELOW
    assert widget.overlaying()
    assert widget._filter_panel.isVisible()
    assert table.geometry().x() < widget._filter_panel.geometry().right()    # darueber


# ---- Liste ----

def test_typ_und_schwierigkeit_sichtbar(widget):
    table = widget.findChild(QTableWidget)
    assert not table.isColumnHidden(2) and not table.isColumnHidden(3)


def test_tooltip_ganze_sequenz_nummeriert(widget, db):
    table = widget.findChild(QTableWidget)
    row = _ids(widget).index(db.ids["lang"])
    tip = table.item(row, 0).toolTip().splitlines()
    assert len(tip) == 20
    assert tip[0] == "1. Swing Thru" and tip[19] == "20. Swing Thru"


def test_sortieren_per_kopfzeile(widget, db):
    header = widget.findChild(QTableWidget).horizontalHeader()
    header.sectionClicked.emit(3)                    # Schwierigkeit aufsteigend
    assert _ids(widget)[-1] == db.ids["square"]       # Hard zuletzt
    assert widget.get_filtered_seq_ids() == _ids(widget)
    header.sectionClicked.emit(3)                    # absteigend
    assert _ids(widget)[0] == db.ids["square"]


def test_zoom_knoepfe_sind_weg(widget):
    assert not hasattr(widget, "_btn_zoom_in")
    widget.set_zoom(150)
    assert "18px" in widget.findChild(QTableWidget).styleSheet()


# ---- Verdrahtung in main.py (Notiz-Shortcode) ----

def test_main_schreibt_und_liest_contains_mode():
    import main

    W = main.P29MainWindow
    notes = []
    seq = SimpleNamespace(get_contains_filter_text=lambda: "Swing Thru; Square Thru",
                          contains_all=lambda: True, get_limit_filter_text=lambda: "")
    f = SimpleNamespace(notes_widget=SimpleNamespace(add_note=notes.append),
                        sequences_widget=seq,
                        dock_notes=SimpleNamespace(setVisible=lambda _v: None,
                                                   raise_=lambda: None))
    W._notes_add_seq_with_filters(f)
    assert 'contains_mode="and"' in notes[0]

    calls = []
    seq2 = SimpleNamespace(
        set_contains_filter=lambda text, all_=None: calls.append((text, all_)),
        set_limit_filter=lambda _t: None, get_filtered_seq_ids=lambda: [])
    f2 = SimpleNamespace(sequences_widget=seq2)
    W._shortcode_sequence_view(f2, {"contains": "Swing Thru; Square Thru",
                                    "contains_mode": "and"})
    assert calls == [("Swing Thru; Square Thru", True)]


def test_limit_wirft_figuren_dahinter_aus_enthaelt(widget):
    tos = {n: to for n, _e, to in widget._calls_for_current_bands(False)
           if n in ("Swing Thru", "Square Thru")}
    frueh, spaet = sorted(tos, key=tos.get)
    _pick(widget, "Swing Thru")
    _pick(widget, "Square Thru")
    widget.set_limit_filter(frueh)
    assert widget.get_contains_filter_text() == frueh
    assert len(_remove_buttons(widget)) == 1
    assert spaet not in widget.get_contains_filter_text()


def test_unbekannte_schwierigkeit_heisst_alle(widget, db):
    widget.rule_set_difficulty("Gibt es nicht")
    assert widget._list_difficulty.selected() == []
    assert set(_ids(widget)) == set(db.ids.values())


def _item(lst, value):
    return lst.item(lst.values().index(value))


def test_schwierigkeit_alle_drei_bleiben_stehen(widget):
    _pick(widget, "Square Thru")                   # square (Hard), beide (Medium)
    lst = widget._list_difficulty
    assert lst.values() == widget._difficulty_order
    easy = _item(lst, "Easy")
    assert easy.text() == "Easy (0)"
    assert not easy.flags() & Qt.ItemIsEnabled
    assert _item(lst, "Hard").flags() & Qt.ItemIsEnabled


def test_einzige_schwierigkeit_ist_angehakt(widget):
    _pick(widget, "Swing Thru")
    _click(widget._list_type, SINGER)              # nur "swing" (Easy) bleibt
    lst = widget._list_difficulty
    assert _item(lst, "Easy").checkState() == Qt.Checked
    assert lst.selected() == []                    # Anzeige, kein zusaetzlicher Filter


def test_typ_ohne_haken_markiert(widget):
    lst = widget._list_type
    _click(lst, SINGER)
    item = _item(lst, SINGER)
    assert item.data(Qt.CheckStateRole) is None
    assert item.isSelected()


def test_tags_ohne_werte_zeigen_hinweis(widget):
    assert widget._tags_none.isVisibleTo(widget)
    assert not widget._list_tags.isVisibleTo(widget)
