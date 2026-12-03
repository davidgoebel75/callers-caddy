"""Mehrfach-Filter im Sequenzen-Widget (intern#186).

Enthaelt mit ODER/UND, Typ, Schwierigkeit und Tags als Mengen (ODER), Anzahl je
Wert unter den uebrigen Filtern und Sortierung nach Typ/Schwierigkeit.
Qt-frei: SequenceFilter rein, Abfrage-Parameter bzw. DB-Ergebnis raus.
"""
from dataclasses import replace

import pytest

from caddy.sequences.sequence_filter import SequenceFilter, filter_query_args, value_counts

SWING = "call_swing_thru"
SQUARE = "call_square_thru"
FERRIS = "call_ferris_wheel"
SINGER = "Singer (Corner progression)"
PATTER = "Patter"


@pytest.fixture
def db(tmp_path, keep):
    from song_db import SongDatabase

    d = keep(SongDatabase(str(tmp_path / "t.db")))
    d.set_call_text_figures("Swing Thru", [SWING], mapped_by="manual")
    d.set_call_text_figures("Square Thru 4", [SQUARE], mapped_by="manual")
    d.set_call_text_figures("Ferris Wheel", [FERRIS], mapped_by="manual")
    d.ids = {
        "swing": d.insert_sequence(["Swing Thru"], seq_type=SINGER,
                                   difficulty="Easy", tags="Party"),
        "square": d.insert_sequence(["Square Thru 4"], seq_type=SINGER,
                                    difficulty="Hard"),
        "beide": d.insert_sequence(["Swing Thru", "Square Thru 4"], seq_type=PATTER,
                                   difficulty="Medium", tags="Workshop"),
        "ferris": d.insert_sequence(["Ferris Wheel"], seq_type=PATTER,
                                    difficulty="Easy", tags="Party"),
    }
    d.recompute_sequence_max_to()
    return d


def _ids(db, flt, **kw):
    return set(db.get_filtered_sequence_ids(**flt.query_args(**kw)))


# ---- Ableitung der Abfrage-Parameter ----

def test_leerer_filter_ist_ohne_einschraenkung():
    args = SequenceFilter().query_args()
    assert args == filter_query_args()
    assert args["entity_id_filter"] is None
    assert args["contains_all"] is False


def test_mengen_werden_durchgereicht():
    flt = SequenceFilter(contains=(SWING, SQUARE), contains_all=True,
                         types=frozenset({SINGER}), difficulties=frozenset({"Easy"}),
                         tags=frozenset({"Party"}))
    args = flt.query_args()
    assert set(args["entity_id_filter"]) == {SWING, SQUARE}
    assert args["contains_all"] is True
    assert set(args["type_filter"]) == {SINGER}
    assert set(args["difficulty_filter"]) == {"Easy"}
    assert set(args["tags_filter"]) == {"Party"}


def test_limit_und_baender_wie_bisher():
    flt = SequenceFilter(limit=42.5, only=True)
    assert flt.query_args(bands={10, 20, 30, 40}) == filter_query_args(
        limit=42.5, only=True, bands={10, 20, 30, 40})


# ---- Enthaelt: ODER / UND ----

def test_enthaelt_oder(db):
    flt = SequenceFilter(contains=(SWING, FERRIS))
    assert _ids(db, flt) == {db.ids["swing"], db.ids["beide"], db.ids["ferris"]}


def test_enthaelt_und(db):
    flt = SequenceFilter(contains=(SWING, SQUARE), contains_all=True)
    assert _ids(db, flt) == {db.ids["beide"]}


def test_enthaelt_und_mit_einer_figur_wie_oder(db):
    assert (_ids(db, SequenceFilter(contains=(SWING,), contains_all=True))
            == _ids(db, SequenceFilter(contains=(SWING,))))


def test_einzelwert_als_text_geht_weiter(db):
    # tools/seq_invariants.py und alte Aufrufer reichen einen Text durch
    assert db.get_filtered_count(entity_id_filter=SWING) == 2
    assert db.get_filtered_count(type_filter=PATTER) == 2


# ---- Typ, Schwierigkeit, Tags: ODER ----

def test_schwierigkeit_oder(db):
    flt = SequenceFilter(difficulties=frozenset({"Easy", "Medium"}))
    assert _ids(db, flt) == {db.ids["swing"], db.ids["beide"], db.ids["ferris"]}


def test_typ_und_tags_verknuepft(db):
    flt = SequenceFilter(types=frozenset({PATTER}), tags=frozenset({"Party", "Workshop"}))
    assert _ids(db, flt) == {db.ids["beide"], db.ids["ferris"]}
    flt = replace(flt, types=frozenset({SINGER}))
    assert _ids(db, flt) == {db.ids["swing"]}


# ---- Anzahl je Wert unter den uebrigen Filtern ----

def _zaehle(db, flt):
    combos = db.get_filtered_value_combos(**flt.without_values().query_args())
    return value_counts(combos, flt)


def test_anzahl_je_typ_beachtet_die_uebrigen_filter(db):
    flt = SequenceFilter(difficulties=frozenset({"Easy"}), types=frozenset({SINGER}))
    total, types, difficulties, _tags = _zaehle(db, flt)
    # der eigene Typ-Filter zaehlt fuer die Typ-Liste nicht mit
    assert types == {SINGER: 1, PATTER: 1}
    # Schwierigkeit zaehlt unter Typ Singer
    assert difficulties == {"Easy": 1, "Hard": 1}
    assert total == len(_ids(db, flt)) == 1


def test_anzahl_ohne_leere_werte(db):
    total, _t, _d, tags = _zaehle(db, SequenceFilter())
    assert tags == {"Party": 2, "Workshop": 1}
    assert total == 4


def test_gesamtzahl_wie_count_abfrage(db):
    for flt in (SequenceFilter(contains=(SWING,)),
                SequenceFilter(contains=(SWING, SQUARE), contains_all=True,
                               tags=frozenset({"Workshop"})),
                SequenceFilter(difficulties=frozenset({"Medium", "Hard"}))):
        assert _zaehle(db, flt)[0] == db.get_filtered_count(**flt.query_args())


# ---- Sortierung ----

def test_sortierung_nach_schwierigkeit_easy_medium_hard(db):
    args = SequenceFilter().query_args()
    ids = db.get_filtered_sequence_ids(sort="difficulty", **args)
    assert ids == [db.ids["swing"], db.ids["ferris"], db.ids["beide"], db.ids["square"]]
    rows = db.get_filtered_sequences(limit=50, offset=0, sort="difficulty", **args)
    assert [r[0] for r in rows] == ids


def test_sortierung_absteigend_und_standard(db):
    args = SequenceFilter().query_args()
    assert db.get_filtered_sequence_ids(**args) == sorted(db.ids.values())
    ids = db.get_filtered_sequence_ids(sort="type", descending=True, **args)
    assert ids[:2] == [db.ids["swing"], db.ids["square"]]   # Singer vor Patter


def test_unbekannte_sortierung_abgelehnt(db):
    with pytest.raises(ValueError):
        db.get_filtered_sequence_ids(sort="id; DROP TABLE sequences",
                                     **SequenceFilter().query_args())


def test_enthaelt_folgt_neuen_daten(db):
    """Die Treffermenge liegt zwischengespeichert in seq_contains; neue Sequenzen
    und geaenderte Zuordnungen muessen trotzdem sofort zaehlen."""
    flt = SequenceFilter(contains=(SWING, SQUARE), contains_all=True)
    assert _ids(db, flt) == {db.ids["beide"]}
    neu = db.insert_sequence(["Square Thru 4", "Swing Thru"], seq_type=SINGER)
    db.recompute_sequence_max_to()
    assert _ids(db, flt) == {db.ids["beide"], neu}
    db.set_call_text_figures("Ferris Wheel", [FERRIS, SWING], mapped_by="manual")
    assert _ids(db, SequenceFilter(contains=(SWING,))) == {
        db.ids["swing"], db.ids["beide"], db.ids["ferris"], neu}
