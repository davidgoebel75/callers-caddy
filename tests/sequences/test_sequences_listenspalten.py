"""Listenspalten im Sequenzen-Fenster frei waehlbar (intern#300).

Spalten Programm, Hoechste Figur, Anzahl Calls, Tags, Beats; ein-/ausblenden und
zuruecksetzen im Kopfzeilen-Menue, Reihenfolge per Ziehen, alles in der INI.
Entity-IDs aus src/reference_calls.json.
"""
import pytest


@pytest.mark.parametrize("teaching_order, name, label", [
    (10.0001, "Circle Left", "01 Circle Left"),
    (10.000101, "Circle Right", "01 Circle Right"),     # Abwandlung: Nummer der Grundform
    (10.003001, "Left Square Thru", "30 Left Square Thru"),
    (90.008, "Wrap To A Formation", "80 Wrap To A Formation"),
])
def test_figur_mit_nummer_aus_der_teaching_order(teaching_order, name, label):
    from sequence_mapper import get_figure_label

    assert get_figure_label(teaching_order, name) == label


def test_figur_ohne_zuordnung_bleibt_leer():
    from sequence_mapper import get_figure_label

    assert get_figure_label(None, None) == ""


# ---- Datenbank ----

@pytest.fixture
def db(tmp_path, keep):
    from song_db import SongDatabase

    d = keep(SongDatabase(str(tmp_path / "t.db")))
    for text, ent in (("Circle Left", "call_circle_left"), ("Swing Thru", "call_swing_thru"),
                      ("Fold", "call_fold"), ("Cross Fold", "call_cross_fold")):
        d.set_call_text_figures(text, [ent], mapped_by="manual")
    d.ids = {
        "kreis": d.insert_sequence(["Circle Left"] * 3, seq_type="Patter", tags="Warmup"),
        "swing": d.insert_sequence(["Circle Left", "Swing Thru"], seq_type="Patter",
                                   tags="Club, Workshop"),
        # Fold und Cross Fold teilen sich die Teaching-Order 29.0062
        "fold": d.insert_sequence(["Fold", "Cross Fold"], seq_type="Patter"),
        "offen": d.insert_sequence(["Unbekannt", "(zero line)"], seq_type="Patter",
                                   tags="Abend"),
    }
    d.recompute_sequence_max_to()
    return d


def _rows(db, **kw):
    return {r[0]: r for r in db.get_filtered_sequences(limit=50, **kw)}


def test_liste_liefert_hoechste_figur_anzahl_calls_und_tags(db):
    rows = _rows(db)
    r = rows[db.ids["swing"]]
    assert (r[20], r[21], r[22]) == ("Swing Thru", 2, "Club, Workshop")
    assert rows[db.ids["kreis"]][20:23] == ("Circle Left", 3, "Warmup")


def test_gleiche_teaching_order_nimmt_die_alphabetisch_erste_figur(db):
    assert _rows(db)[db.ids["fold"]][20] == "Cross Fold"


def test_ohne_zuordnung_keine_figur_und_endmarke_zaehlt_mit(db):
    r = _rows(db)[db.ids["offen"]]
    assert r[20] is None and r[21] == 2


@pytest.mark.parametrize("sort, erste", [
    ("figure", "kreis"),     # Circle Left vor Fold vor Swing Thru, ohne Zuordnung zuletzt
    ("calls", "swing"),      # 2 Calls (wie fold und offen, dann nach Import)
    ("tags", "offen"),       # Abend, Club …, Warmup, ohne Tags zuletzt
])
def test_sortieren_nach_neuen_spalten(db, sort, erste):
    ids = [r[0] for r in db.get_filtered_sequences(limit=50, sort=sort)]
    assert ids[0] == db.ids[erste]


# ---- Sequenzen-Fenster ----

SINGER = "Singer (Corner progression)"


@pytest.fixture
def wdb(tmp_path, keep):
    from song_db import SongDatabase

    d = keep(SongDatabase(str(tmp_path / "w.db")))
    d.set_call_text_figures("Swing Thru", ["call_swing_thru"], mapped_by="manual")
    d.set_call_text_figures("Square Thru 4", ["call_square_thru"], mapped_by="manual")
    d.ids = {
        "patter": d.insert_sequence(["Swing Thru", "Square Thru 4"], seq_type="Patter",
                                    difficulty="Easy", tags="Club"),
        "singer": d.insert_sequence(["Swing Thru"], seq_type=SINGER, difficulty="Hard"),
    }
    d.recompute_sequence_max_to()
    return d


@pytest.fixture
def settings(tmp_path):
    from PySide6.QtCore import QSettings

    return QSettings(str(tmp_path / "cc.ini"), QSettings.IniFormat)


def _fenster(keep, wdb, settings):
    from sequences_widget import SequencesWidget

    w = keep(SequencesWidget(wdb, settings=settings))
    w.resize(1200, 500)
    w.show()
    w.set_type_filter("")
    return w


@pytest.fixture
def fenster(keep, wdb, settings):
    return _fenster(keep, wdb, settings)


def _table(w):
    from PySide6.QtWidgets import QTableWidget

    return w.findChild(QTableWidget)


def _col(w, key):
    from i18n import _t

    t = _table(w)
    return next(c for c in range(t.columnCount())
                if t.horizontalHeaderItem(c).text() == _t(key))


def _zelle(w, seq_id, key):
    from PySide6.QtCore import Qt

    t = _table(w)
    row = next(r for r in range(t.rowCount()) if t.item(r, 0).data(Qt.UserRole) == seq_id)
    return t.item(row, _col(w, key))


def _haken(w):
    """{Spaltentitel: angehakt} aus dem Kopfzeilen-Menue (Kind des Fensters,
    raeumt mit ihm ab)."""
    menu = w._header_menu()
    return {a.text(): a.isChecked() for a in menu.actions() if a.isCheckable()}


def _menue_aktion(w, text):
    next(a for a in w._header_menu().actions() if a.text() == text).trigger()


def _beats_fertig(w):
    from PySide6.QtCore import QCoreApplication

    for _ in range(50):
        QCoreApplication.processEvents()


def test_menue_bietet_alle_spalten_ausser_sequenz_und_startet_wie_bisher(fenster):
    from i18n import _t

    assert _haken(fenster) == {
        _t("header_program"): False, _t("header_type"): True,
        _t("header_difficulty"): True, _t("header_highest_figure"): False,
        _t("header_call_count"): False, _t("header_tags"): False,
        _t("header_beats"): False,
    }
    t = _table(fenster)
    sichtbar = [t.horizontalHeaderItem(c).text() for c in range(t.columnCount())
                if not t.isColumnHidden(c)]
    assert sichtbar == [_t("header_sequence"), _t("header_type"), _t("header_difficulty")]


def test_neue_spalten_zeigen_programm_figur_anzahl_und_tags(fenster, wdb):
    from i18n import _t

    for key in ("header_program", "header_highest_figure", "header_call_count",
                "header_tags"):
        _menue_aktion(fenster, _t(key))
    p = wdb.ids["patter"]
    assert _zelle(fenster, p, "header_program").text() == "Basic 2"
    assert _zelle(fenster, p, "header_highest_figure").text() == "38 Swing Thru"
    assert _zelle(fenster, p, "header_call_count").text() == "2"
    assert _zelle(fenster, p, "header_tags").text() == "Club"


def test_beats_nur_bei_sichtbarer_spalte_singer_mit_ampel(fenster, wdb):
    from i18n import _t

    _beats_fertig(fenster)
    assert _zelle(fenster, wdb.ids["patter"], "header_beats").text() == ""
    _menue_aktion(fenster, _t("header_beats"))
    _beats_fertig(fenster)
    patter = _zelle(fenster, wdb.ids["patter"], "header_beats")
    singer = _zelle(fenster, wdb.ids["singer"], "header_beats")
    assert patter.text() == "16" and patter.icon().isNull()      # 6 + 10 nach CALLERLAB
    assert singer.text() == "14–30" and not singer.icon().isNull()   # + Swing and Promenade


def test_beats_kopfzeile_sortiert_nicht_figur_schon(fenster, wdb):
    from i18n import _t

    _menue_aktion(fenster, _t("header_beats"))
    _menue_aktion(fenster, _t("header_highest_figure"))
    header = _table(fenster).horizontalHeader()
    vorher = fenster._sort
    header.sectionClicked.emit(_col(fenster, "header_beats"))
    assert fenster._sort == vorher
    header.sectionClicked.emit(_col(fenster, "header_highest_figure"))
    assert fenster._sort == ("figure", False)
    assert header.sortIndicatorSection() == _col(fenster, "header_highest_figure")


def test_spalten_reihenfolge_und_sichtbarkeit_bleiben_gemerkt(fenster, keep, wdb, settings):
    from i18n import _t

    _menue_aktion(fenster, _t("header_tags"))
    _menue_aktion(fenster, _t("header_type"))
    header = _table(fenster).horizontalHeader()
    tags = _col(fenster, "header_tags")
    header.moveSection(header.visualIndex(tags), 0)
    w2 = _fenster(keep, wdb, settings)
    h2 = _table(w2).horizontalHeader()
    assert h2.visualIndex(_col(w2, "header_tags")) == 0
    assert _haken(w2)[_t("header_tags")] and not _haken(w2)[_t("header_type")]


def test_alte_einstellung_ausgeblendeter_spalten_wird_uebernommen(keep, wdb, settings):
    from i18n import _t

    settings.setValue("sequences/hidden_columns", "difficulty")
    w = _fenster(keep, wdb, settings)
    haken = _haken(w)
    assert haken[_t("header_type")] and not haken[_t("header_difficulty")]


def test_spalten_zuruecksetzen(fenster, keep, wdb, settings):
    from i18n import _t

    _menue_aktion(fenster, _t("header_tags"))
    _menue_aktion(fenster, _t("header_type"))
    header = _table(fenster).horizontalHeader()
    header.moveSection(header.visualIndex(_col(fenster, "header_difficulty")), 0)
    _menue_aktion(fenster, _t("seq_columns_reset"))
    t = _table(fenster)
    sichtbar = sorted((header.visualIndex(c), t.horizontalHeaderItem(c).text())
                      for c in range(t.columnCount()) if not t.isColumnHidden(c))
    assert [s for _v, s in sichtbar] == [
        _t("header_sequence"), _t("header_type"), _t("header_difficulty")]
    w2 = _fenster(keep, wdb, settings)
    assert not _haken(w2)[_t("header_tags")]


@pytest.mark.parametrize("sort, letzte", [("figure", "offen"), ("tags", "fold")])
def test_ohne_figur_oder_tags_auch_absteigend_zuletzt(db, sort, letzte):
    ids = [r[0] for r in db.get_filtered_sequences(limit=50, sort=sort, descending=True)]
    assert ids[-1] == db.ids[letzte]


def test_programm_nach_figur_startet_aufsteigend(fenster):
    from i18n import _t

    _menue_aktion(fenster, _t("header_program"))
    _menue_aktion(fenster, _t("header_highest_figure"))
    header = _table(fenster).horizontalHeader()
    header.sectionClicked.emit(_col(fenster, "header_highest_figure"))
    header.sectionClicked.emit(_col(fenster, "header_program"))
    assert fenster._sort == ("figure", False)
    assert header.sortIndicatorSection() == _col(fenster, "header_program")


def test_gemerkte_kopfzeile_mit_anderer_spaltenzahl_gilt_nicht(keep, wdb, settings):
    from i18n import _t

    w = _fenster(keep, wdb, settings)
    _menue_aktion(w, _t("header_tags"))
    state = settings.value("sequences/header_state")
    anzahl, _sep, rest = state.partition(":")
    settings.setValue("sequences/header_state", f"{int(anzahl) - 1}:{rest}")
    assert not _haken(_fenster(keep, wdb, settings))[_t("header_tags")]
