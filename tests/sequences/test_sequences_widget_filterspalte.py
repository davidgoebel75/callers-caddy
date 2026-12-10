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


@pytest.mark.parametrize("start, gemerkt, offen", [
    ("open", False, True),      # intern#299: fester Startzustand siegt
    ("closed", True, False),
    ("last", False, False),     # wie bisher: der gemerkte Zustand
    (None, False, False),       # ohne Eintrag: wie bisher
])
def test_startzustand_der_filterspalte(keep, db, settings, start, gemerkt, offen):
    from sequences_widget import SequencesWidget

    settings.setValue("sequences/filter_panel_open", gemerkt)
    if start is not None:
        settings.setValue("sequences/filter_panel_start", start)
    w = keep(SequencesWidget(db, settings=settings))
    assert w.filter_panel_open() is offen


def test_fester_startzustand_merkt_auf_und_zuklappen_trotzdem(keep, db, settings):
    from sequences_widget import SequencesWidget

    settings.setValue("sequences/filter_panel_start", "closed")
    w = keep(SequencesWidget(db, settings=settings))
    w.show()
    w._btn_panel_expand.click()
    assert w.filter_panel_open()
    assert settings.value("sequences/filter_panel_open", type=bool) is True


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
    # intern#215: erst an der Mindestbreite der Knopfzeile stehen bleiben,
    # dann brechen die Knopfgruppen um; das zweite resize kommt durch
    # (wie test_leiste_bricht_um_..., ein drittes ist nicht noetig)
    for _ in range(2):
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

def test_main_filter_in_notizen_auch_wenn_noch_zu():
    """Review #224: "-> Filter" oeffnet die Notizen wie +Notiz und schreibt den
    ganzen Filter; der Shortcode setzt ihn als Ganzes."""
    import main

    W = main.P29MainWindow
    notes = []
    f = SimpleNamespace(notes_widget=None, dock_notes=SimpleNamespace(
        setVisible=lambda _v: None, raise_=lambda: None))
    f._notes_require_location = lambda: True
    f._notes_ensure_init = lambda: setattr(
        f, "notes_widget", SimpleNamespace(add_note=notes.append))
    f.sequences_widget = SimpleNamespace(
        filter_shortcode_params=lambda: {"type": PATTER, "only": 1})
    W._notes_add_seq_with_filters(f)
    assert notes == [f'[sequence_view type="{PATTER}" only=1]']

    got = []
    f2 = SimpleNamespace(sequences_widget=SimpleNamespace(
        apply_filter_params=got.append, get_filtered_seq_ids=lambda: []))
    W._shortcode_sequence_view(f2, {"type": PATTER, "only": 1})
    assert got == [{"type": PATTER, "only": 1}]


def test_filter_als_shortcode_hin_und_zurueck(widget, db):
    from shortcode_parser import parse_shortcodes, shortcode_text

    widget.set_contains_filter("Swing Thru; Square Thru", all_=True)
    _click(widget._list_type, PATTER)
    widget.rule_set_difficulty("Medium")
    flt, ids = widget.current_filter(), _ids(widget)
    assert ids == [db.ids["beide"]]
    text = shortcode_text("sequence_view", widget.filter_shortcode_params())
    widget.reset_filters()
    _click(widget._list_type, SINGER)                # anderer Zustand vorher
    assert widget.apply_filter_params(parse_shortcodes(text)[0].params)
    assert widget.current_filter() == flt
    assert _ids(widget) == ids
    # fehlende Schluessel = kein Filter, nur id= laesst den Filter stehen
    assert not widget.apply_filter_params({"id": 5})
    assert widget.current_filter() == flt
    assert widget.apply_filter_params({"only": 0})
    assert widget.current_filter() == type(flt)()


def test_filter_shortcode_laedt_einmal(widget, monkeypatch):
    calls = []
    monkeypatch.setattr(widget, "_load_sequences", lambda **kw: calls.append(kw))
    widget.apply_filter_params({"contains": "Swing Thru", "limit": "Swing Thru",
                                "only": 0})
    assert len(calls) == 1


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


def test_schwierigkeit_zeigt_nur_werte_mit_treffern(widget):
    """Thomas nach Review #224: wie Tags nur die Werte, die es noch gibt
    (vorher blieben alle stehen, die ohne Treffer grau mit (0))."""
    _pick(widget, "Square Thru")                   # square (Hard), beide (Medium)
    lst = widget._list_difficulty
    assert set(lst.values()) == {"Hard", "Medium"}      # kein "Easy (0)"


def test_einzige_schwierigkeit_ohne_haken(widget):
    """Kein Haken, der sich nur ergibt: Haken heisst gewaehlt (Review #224)."""
    _pick(widget, "Swing Thru")
    _click(widget._list_type, SINGER)              # nur "swing" (Easy) bleibt
    lst = widget._list_difficulty
    assert lst.values() == ["Easy"]
    assert _item(lst, "Easy").checkState() == Qt.Unchecked
    _click(lst, "Easy")
    assert _item(lst, "Easy").checkState() == Qt.Checked
    assert lst.selected() == ["Easy"]


def test_typ_ohne_haken_markiert(widget):
    lst = widget._list_type
    _click(lst, SINGER)
    item = _item(lst, SINGER)
    assert item.data(Qt.CheckStateRole) is None
    assert item.isSelected()


def test_tags_ohne_werte_zeigen_hinweis(widget):
    assert widget._tags_none.isVisibleTo(widget)
    assert not widget._list_tags.isVisibleTo(widget)


def test_nur_heisst_hoechstes_programm(widget):
    assert widget._check_only_program.text() == _t("check_only_program")
    assert _t("check_only_program") != "Nur"


def test_typ_und_schwierigkeit_ausblendbar_bleibt_gemerkt(widget, keep, db, settings):
    from sequences_widget import SequencesWidget

    table = widget.findChild(QTableWidget)
    menu = widget._header_menu()
    keep(menu)
    actions = menu.actions()
    assert [a.text() for a in actions] == [_t("header_type"), _t("header_difficulty")]
    assert all(a.isChecked() for a in actions)
    actions[0].setChecked(False)                     # Typ aus
    assert table.isColumnHidden(2) and not table.isColumnHidden(3)
    assert not table.isColumnHidden(0)
    w2 = keep(SequencesWidget(db, settings=settings))
    t2 = w2.findChild(QTableWidget)
    assert t2.isColumnHidden(2) and not t2.isColumnHidden(3)
    w2.set_column_visible(2, True)
    assert not t2.isColumnHidden(2)


def test_leiste_bricht_um_damit_die_spalte_ueberlagern_kann(widget):
    """Review #224: Die Leiste unten bestimmte die Mindestbreite (472 px
    offscreen), das Dock kam kaum unter die Schwelle. Erst an der
    Mindestbreite stehen bleiben, dann umbrechen und schmaler werden."""
    for _ in range(2):
        widget.resize(400, 500)
    assert widget.width() == 400
    assert widget.overlaying()
    widget.resize(900, 500)                          # breit: wieder eine Zeile
    assert widget._bar.direction() == widget._bar.Direction.LeftToRight


def test_statustext_wird_nicht_abgeschnitten_sondern_umgebrochen(widget):
    """Thomas in der App: Die Knoepfe passten noch, der Statustext wurde
    abgeschnitten ("688 von 11..."). Umbrechen, sobald er nicht mehr ganz passt."""
    status = widget._label_status
    status.setText("688 von 11 234 Sequenzen")
    info = widget._bar_info
    # intern#215: alle Knoepfe in einer Zeile, auch wenn sie gerade umbrechen
    knapp = 12 + info.minimumSize().width() + 6 + widget.actions_row_width()
    voll = 12 + info.sizeHint().width() + 6 + widget.actions_row_width()
    assert voll - knapp > 40
    widget.resize((knapp + voll) // 2, 500)          # Knoepfe passen, Text nicht ganz
    assert widget._bar.direction() == widget._bar.Direction.TopToBottom
    assert status.width() >= status.sizeHint().width()
    widget.resize(voll + 20, 500)
    assert widget._bar.direction() == widget._bar.Direction.LeftToRight


def test_mindestbreite_im_dock_deckt_spalte_und_knoepfe(widget, quelltext):
    """Review #224 (David): _make_dock erlaubt 50 px, das Dock liess sich auf
    130 px ziehen und schnitt Filterspalte und Knoepfe ab."""
    import main

    breite = widget.dock_minimum_width()
    assert breite >= widget._PANEL_WIDTH + 12
    # intern#215: die Knopfgruppen rutschen notfalls untereinander
    for gruppe in (widget._bar_notes, widget._bar_edit):
        assert breite >= gruppe.minimumSize().width() + 12
    assert breite < widget._OVERLAY_BELOW                # Ueberlagern bleibt erreichbar
    assert quelltext.code("self.sequences_widget.setMinimumWidth("
                          "self.sequences_widget.dock_minimum_width())") in \
        quelltext(main.P29MainWindow)


# ---- Freitext (Review #224) ----

def test_freitext_sucht_im_wortlaut_nach_tipppause(widget, db):
    edit = widget._edit_text
    edit.setText("square THRU")                    # Gross/klein egal, Teilwort
    assert widget._text_timer.isActive()           # erst nach der Tipppause
    assert len(_ids(widget)) == len(db.ids)
    widget._text_timer.timeout.emit()
    assert set(_ids(widget)) == {db.ids["square"], db.ids["beide"]}
    assert widget._rail_count.text() == "1"


def test_freitext_im_shortcode_und_zuruecksetzen(widget, db):
    from shortcode_parser import parse_shortcodes, shortcode_text

    widget._edit_text.setText('Swing "Thru"')
    widget._text_timer.timeout.emit()
    params = widget.filter_shortcode_params()
    assert params["text"] == "Swing Thru"         # Anfuehrungszeichen raus
    text = shortcode_text("sequence_view", params)
    widget.reset_filters()
    assert widget._edit_text.text() == ""
    assert widget.apply_filter_params(parse_shortcodes(text)[0].params)
    assert widget.current_filter().text == "Swing Thru"
    assert set(_ids(widget)) == {db.ids["swing"], db.ids["beide"], db.ids["lang"]}


def test_freitext_trifft_zeilen_ohne_zuordnung_und_nimmt_prozent_woertlich(db):
    from caddy.sequences.sequence_filter import SequenceFilter

    rot = db.insert_sequence(["Zauberwort 50% Thru"], seq_type=PATTER)

    def ids(text):
        args = SequenceFilter(text=text).query_args(show_hidden=True)
        return set(db.get_filtered_sequence_ids(**args))

    assert ids("zauberwort") == {rot}
    assert ids("50%") == {rot}
    assert ids("%") == {rot}                       # nicht "alles"
    assert ids("_") == set()
