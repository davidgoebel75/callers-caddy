"""Ausgeblendete Sequenzen in drei Stufen (intern#258).

Stufe 3 ("immer anzeigen"): Die roten Sequenzen kommen immer dazu, die
Tanzprogramm-Wahl filtert die uebrigen aber weiter (Entscheidung David: B).
Limit und "Nur" lassen rote sichtbar, Enthaelt filtert sie nach ihren
zugeordneten Figuren. Filter- und Programmwechsel aendern daran nichts; der
Rechtsklick schaltet bis zum naechsten Start hin und her.

Entity-IDs aus src/reference_calls.json.
"""
import pytest
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QLabel, QMenu, QTableWidget

from i18n import _t
from caddy.sequences.sequence_filter import filter_query_args

SWING_THRU = "call_swing_thru"          # Mainstream, Teaching-Order 20.0038
LOAD_THE_BOAT = "call_load_the_boat"    # Plus, Teaching-Order 39.0007
MS = "Swing Thru"
PLUS = "Load the Boat"
UNMAPPED = "Heads Frobnicate"           # bewusst ohne Zuordnung
SINGER = "Singer (Corner progression)"
PATTER = "Patter"


@pytest.fixture
def db(tmp_path, keep):
    from song_db import SongDatabase

    d = keep(SongDatabase(str(tmp_path / "t.db")))
    d.set_call_text_figures(MS, [SWING_THRU], mapped_by="manual")
    d.set_call_text_figures(PLUS, [LOAD_THE_BOAT], mapped_by="manual")
    d.ids = {
        "ms": d.insert_sequence([MS], seq_type=SINGER),
        "plus": d.insert_sequence([MS, PLUS], seq_type=SINGER),
        # rot, zugeordnete Figur Mainstream
        "rot_ms": d.insert_sequence([MS, UNMAPPED], seq_type=SINGER),
        # rot, zugeordnete Figur Plus
        "rot_plus": d.insert_sequence([PLUS, UNMAPPED], seq_type=SINGER),
        # rot, gar nichts zugeordnet
        "rot_neu": d.insert_sequence([UNMAPPED], seq_type=SINGER),
        "rot_patter": d.insert_sequence([UNMAPPED], seq_type=PATTER),
    }
    d.recompute_sequence_max_to()
    return d


ROTE_SINGER = {"rot_ms", "rot_plus", "rot_neu"}


def _names(db, ids):
    by_id = {v: k for k, v in db.ids.items()}
    return {by_id[i] for i in ids}


def _query(db, **kw):
    return _names(db, db.get_filtered_sequence_ids(
        **filter_query_args(include_hidden=True, **kw)))


# ------------------------------------------------------------- Abfrage --

def test_programmwahl_filtert_weiter_rote_kommen_dazu(db):
    assert _query(db, bands={20}, seq_type=SINGER) == {"ms"} | ROTE_SINGER


def test_ohne_stufe_3_bleiben_rote_aus(db):
    args = filter_query_args(bands={20}, seq_type=SINGER)
    assert _names(db, db.get_filtered_sequence_ids(**args)) == {"ms"}


def test_limit_mit_programmwahl_laesst_rote_sichtbar(db):
    assert _query(db, bands={20, 39}, limit=20.0038, seq_type=SINGER) == (
        {"ms"} | ROTE_SINGER)


def test_nur_laesst_rote_sichtbar(db):
    assert _query(db, bands={20, 39}, only=True, seq_type=SINGER) == (
        {"plus"} | ROTE_SINGER)


def test_limit_ohne_programmwahl_laesst_rote_sichtbar(db):
    assert _query(db, limit=20.0038, seq_type=SINGER) == {"ms"} | ROTE_SINGER


def test_nur_ohne_programmwahl_laesst_rote_sichtbar(db):
    assert _query(db, limit=39.0007, only=True, seq_type=SINGER) == (
        {"plus"} | ROTE_SINGER)


def test_enthaelt_filtert_auch_rote(db):
    assert _query(db, bands={20, 39}, contains=LOAD_THE_BOAT) == {
        "plus", "rot_plus"}


def test_typ_filtert_auch_rote(db):
    assert _query(db, bands={20}, seq_type=PATTER) == {"rot_patter"}


def test_aussetzen_geht_vor_stufe_3(db):
    """Temporaeres Einblenden (Rechtsklick in Stufe 1/2) setzt die
    Programmwahl wie bisher ganz aus."""
    args = filter_query_args(bands={20}, seq_type=SINGER, show_hidden=True,
                             include_hidden=True)
    assert _names(db, db.get_filtered_sequence_ids(**args)) == (
        {"ms", "plus"} | ROTE_SINGER)


# -------------------------------------------------------------- Widget --

@pytest.fixture
def widget(qapp, db, keep):
    from sequences_widget import SequencesWidget

    w = keep(SequencesWidget(db))
    w.set_type_filter(SINGER)
    w.set_program_bands({20})
    w.set_including_hidden(True)
    return w


def _ids(w):
    t = w.findChild(QTableWidget)
    return _names(w.db, {t.item(r, 0).data(Qt.UserRole)
                         for r in range(t.rowCount())})


def _status(w):
    return " ".join(lb.text() for lb in w.findChildren(QLabel))


def _rechtsklick_leer(w, monkeypatch, waehle=None):
    import sequences_widget

    gesehen = []

    class _StummesMenue(QMenu):
        def exec(self, *_a):
            gesehen.extend(act.text() for act in self.actions())
            for act in self.actions():
                if act.text() == waehle:
                    act.trigger()

    monkeypatch.setattr(sequences_widget, "QMenu", _StummesMenue)
    table = w.findChild(QTableWidget)
    table.customContextMenuRequested.emit(table.rect().bottomRight())
    return gesehen


def test_stufe_3_zeigt_rote_mit_programmwahl(widget):
    assert _ids(widget) == {"ms"} | ROTE_SINGER
    assert _t("sequences_including_hidden") in _status(widget)
    assert _t("sequences_program_selection_suspended") not in _status(widget)


def test_stufe_3_uebersteht_filterwechsel(widget):
    widget.set_type_filter(PATTER)
    assert _ids(widget) == {"rot_patter"}
    widget.set_type_filter(SINGER)
    assert _ids(widget) == {"ms"} | ROTE_SINGER


def test_stufe_3_uebersteht_programmwechsel(widget):
    widget.set_program_bands({20, 39})
    assert _ids(widget) == {"ms", "plus"} | ROTE_SINGER


def test_rechtsklick_schaltet_stufe_3_hin_und_her(widget, monkeypatch):
    zeigen = _t("ctx_show_hidden_sequences")
    ausblenden = _t("ctx_hide_unmapped_sequences")

    gesehen = _rechtsklick_leer(widget, monkeypatch, waehle=ausblenden)
    assert ausblenden in gesehen and zeigen not in gesehen
    assert _ids(widget) == {"ms"}
    assert _t("sequences_including_hidden") not in _status(widget)

    widget.set_program_bands({20, 39})          # bleibt ausgeblendet
    assert _ids(widget) == {"ms", "plus"}

    gesehen = _rechtsklick_leer(widget, monkeypatch, waehle=zeigen)
    assert zeigen in gesehen and ausblenden not in gesehen
    # wieder Stufe 3: Programmwahl filtert weiter, ueber Wechsel hinweg
    widget.set_program_bands({20})
    assert _ids(widget) == {"ms"} | ROTE_SINGER


def test_halten_beendet_das_aussetzen_nicht(qapp, db, keep):
    """Stufe 2: Waehrend app_started laufen Regeln, deren Filterwechsel das
    Einblenden nicht beenden; der erste Wechsel danach schon."""
    from sequences_widget import SequencesWidget

    w = keep(SequencesWidget(db))
    w.set_program_bands({20})
    w.show_hidden_sequences()
    with w.holding_hidden():
        w.set_type_filter(SINGER)
        w.set_program_bands({20, 39})
    assert w.showing_hidden
    assert _ids(w) == {"ms", "plus"} | ROTE_SINGER
    w.set_type_filter(PATTER)
    assert not w.showing_hidden


def test_rechtsklick_nach_voruebergehendem_einblenden_in_stufe_3(
        widget, monkeypatch):
    """Review: Der Sequenz-Editor blendet nach dem Speichern einer neuen
    Sequenz voruebergehend ein. Auch dann schaltet der Rechtsklick in
    Stufe 3 die roten wirklich aus."""
    widget.show_hidden_sequences()
    ausblenden = _t("ctx_hide_unmapped_sequences")
    gesehen = _rechtsklick_leer(widget, monkeypatch, waehle=ausblenden)
    assert ausblenden in gesehen
    assert _ids(widget) == {"ms"}
    assert not widget.including_hidden and not widget.showing_hidden
