"""intern#164: Beat-Rechnung (caddy.beats.calc) gegen die echte Pflegedatei."""
import csv
from pathlib import Path

import pytest

from caddy.beats import calc

CSV_PATH = Path(__file__).resolve().parents[2] / "tools" / "beats" / "callerlab_timing.csv"


@pytest.fixture(scope="module")
def table():
    with open(CSV_PATH, encoding="utf-8-sig", newline="") as f:
        return calc.BeatTable(list(csv.DictReader(f, delimiter=";")))


def lb(table, ents, text, **kw):
    b = calc.line_beats(table, ents, text, **kw)
    return b.lo, b.hi, set(b.flags)


@pytest.mark.parametrize("ents, text, lo, hi", [
    (["call_pass_thru"], "Pass Thru", 2, 2),
    (["call_square_thru"], "Square Thru", 10, 10),            # Standard FC 4
    (["call_square_thru"], "Square Thru 2", 5, 5),
    (["call_square_thru"], "Square Thru 3", 7, 8),            # bereich
    (["call_square_thru"], "Heads Square Thru 4", 10, 10),    # gerade: kein SS-Zuschlag
    (["call_couples_promenade"], "Promenade 1/2", 8, 8),
    (["call_eight_chain_thru"], "Eight Chain Thru", 20, 20),
    (["call_eight_chain_thru"], "Eight Chain 4", 10, 10),     # 2 + 3 + 2 + 3
    (["call_eight_chain_thru"], "Eight Chain 3", 7, 7),       # 2 + 3 + 2
])
def test_einzelne_calls(table, ents, text, lo, hi):
    assert lb(table, ents, text)[:2] == (lo, hi)


def test_ss_zeile_nur_aus_dem_squared_set(table):
    assert lb(table, ["call_pass_thru"], "Heads Pass Thru", squared_set=True)[:2] == (4, 4)
    assert lb(table, ["call_pass_thru"], "Heads Pass Thru", squared_set=False)[:2] == (2, 2)


def test_ss_ungerade_square_thru_plus_zwei(table):
    # SS odd numbers: add 2 to previous count -> FC 3 (7-8) + 2
    assert lb(table, ["call_square_thru"], "Heads Square Thru 3", squared_set=True)[:2] == (9, 10)


def test_separate_around_ohne_pass_thru_zieht_zwei_ab(table):
    e = ["call_separate_around_to_a_line"]
    assert lb(table, e, "Separate Around 1 to a Line")[:2] == (6, 6)
    assert lb(table, e, "Separate Around 2 to a Line")[:2] == (8, 8)
    assert lb(table, e, "Pass Thru, Separate Around 1 to a Line")[:2] == (8, 8)


def test_supercalls(table):
    # Explode and (Anything): 2 + Call
    assert lb(table, ["concept_explode_and_anything", "call_square_thru"],
              "Explode And 1/2 Square Thru")[:2] == (7, 7)     # 2 + Square Thru 2 (5)
    assert lb(table, ["concept_explode_and_anything", "call_pass_thru"],
              "Explode And Pass Thru")[:2] == (4, 4)
    # Clover and (Anything): max(4, Call)
    assert lb(table, ["concept_clover_and_anything", "call_pass_thru"],
              "Clover And Pass Thru")[:2] == (4, 4)
    assert lb(table, ["concept_clover_and_anything", "call_square_thru"],
              "Clover And Square Thru 4")[:2] == (10, 10)
    # (Anything) and Cross: Call + 2
    assert lb(table, ["call_anything_and_cross", "call_named_dancers_trade"],
              "Centers Trade And Cross")[:2] == (5, 5)


def test_transfer_and_anything_beginnt_auf_beat_fuenf(table):
    e = ["concept_transfer_and_anything"]
    assert lb(table, e + ["call_pass_thru"], "Transfer And Pass Thru")[:2] == (8, 8)
    assert lb(table, e + ["call_square_thru"], "Transfer And Square Thru 4")[:2] == (14, 14)


def test_kombination_all_4_couples(table):
    lo, hi, flags = lb(table, ["concept_all_4_couples", "call_pass_thru"], "All 4 Couples Pass Thru")
    assert (lo, hi) == (8, 8) and not flags


def test_not_timed_und_unbekannt(table):
    lo, hi, flags = lb(table, ["concept_any_hand", "call_pass_thru"], "Any Hand Pass Thru")
    assert (lo, hi) == (2, 2) and calc.NOT_TIMED in flags
    assert calc.UNKNOWN in lb(table, ["call_gibt_es_nicht"], "Foo")[2]
    assert calc.UNKNOWN in lb(table, [], "Foo")[2]


def test_dynamisch_mit_und_ohne_taminations(table):
    e = ["call_swing", "call_couples_promenade"]
    lo, hi, flags = lb(table, e, "Swing & Promenade")
    assert calc.DYNAMIC in flags
    lo, hi, flags = lb(table, e, "Swing & Promenade", tam_beats=22)
    assert (lo, hi) == (22, 22) and flags == {calc.TAMINATIONS}
    # fester Call: Taminations ersetzt nichts
    assert lb(table, ["call_pass_thru"], "Pass Thru", tam_beats=5)[:2] == (2, 2)


def test_summe_ampel_und_anzeige():
    B = calc.Beats
    total = calc.sequence_beats([B(10, 10), B(7, 8), B(40, 46)])
    assert (total.lo, total.hi) == (57, 64)
    assert calc.traffic_light(total) == calc.GREEN
    assert calc.traffic_light(B(60, 66)) == calc.YELLOW
    assert calc.traffic_light(B(60, 69)) == calc.RED
    open_end = frozenset({calc.UNKNOWN})
    assert calc.traffic_light(B(60, 60, open_end)) == calc.NEUTRAL
    assert calc.traffic_light(B(66, 66, open_end)) == calc.YELLOW
    assert calc.traffic_light(B(70, 70, frozenset({calc.NOT_TIMED}))) == calc.RED
    assert calc.fmt(B(7, 8)) == "7–8"
    assert calc.fmt(B(58, 58, frozenset({calc.NOT_TIMED}))) == "≥ 58 + ?"


def test_abweichung_ab_zwei_beats():
    b = calc.Beats(6, 8)
    assert calc.deviation(b, 7) == 0
    assert calc.deviation(b, 4) == -2 and calc.warn_deviation(b, 4)
    assert not calc.warn_deviation(b, 9)


@pytest.mark.parametrize("text, factor", [
    ("Split Circulate Twice", 2), ("Swing Thru Double", 2), ("Double Pass Thru", 1),
    ("Circulate 1 & 1/2", 1.5), ("Circulate One and a Half", 1.5), ("Pass Thru", 1),
])
def test_wiederholung(text, factor):
    assert calc.repeat_factor(text) == factor


def test_wiederholung_in_der_rechnung(table):
    assert lb(table, ["call_split_circulate"], "Split Circulate Twice")[:2] == (8, 8)


def test_cloverleaf_mit_gruppe_vier_aktive(table):
    assert lb(table, ["call_cloverleaf"], "Cloverleaf")[:2] == (8, 8)
    assert lb(table, ["call_cloverleaf"], "Outsides Cloverleaf")[:2] == (6, 6)


# ---- Luecken aus Mutation Testing, dritte Runde (intern#209) ----
# Kuenstliche Tabelle: Werte so gewaehlt, dass jede Rechenregel ein eigenes Ergebnis hat.

def _row(ids, typ="fest", beats="", bis="", regel="", std="", chart="MS", **extra):
    return dict(entity_ids=ids, typ=typ, beats=str(beats), beats_bis=str(bis),
                variante_regel=regel, standard=std, programm=chart, **extra)


def mini(*rows):
    return calc.BeatTable(rows)


def test_leere_zeile_hat_null_beats(table):
    assert lb(table, [], "Foo") == (0, 0, {calc.UNKNOWN})
    assert calc._value({"beats": ""}) == (0, 0)
    assert calc._value({}) == (0, 0)


def test_unbekannter_call_bricht_die_zeile_nicht_ab():
    t = mini(_row("b", beats=3))
    assert lb(t, ["gibt_es_nicht", "b"], "x") == (3, 3, {calc.UNKNOWN})


def test_dynamischer_einzelcall():
    t = mini(_row("d", typ="dynamisch", beats=6, bis=8))
    assert lb(t, ["d"], "x") == (6, 8, {calc.DYNAMIC})


def test_minus_pass_thru_haelt_pass_thru_aus_dem_mapping_und_null_als_untergrenze():
    t = mini(_row("call_pass_thru", beats=2),
             _row("s", beats=1, regel="minus_pass_thru"))
    assert lb(t, ["s"], "Separate")[:2] == (0, 0)                     # 1 - 2, nicht unter 0
    assert lb(t, ["call_pass_thru", "s"], "PT, Separate")[:2] == (3, 3)   # Pass Thru im Mapping


def test_parts_ungerade_und_gerade_mit_bereich():
    t = mini(_row("e", beats=20, std="1"),
             _row("e", variante="odd part", beats=2, bis=3, regel="parts"),
             _row("e", variante="even part", beats=4, bis=6, regel="parts"))
    assert lb(t, ["e"], "Eight Chain 3")[:2] == (2 + 4 + 2, 3 + 6 + 3)


def test_parts_nur_eine_zeile_gilt_auch_fuer_gerade_teile():
    t = mini(_row("e", beats=20, std="1"),
             _row("e", variante="part", beats=2, bis=3, regel="parts"))
    assert lb(t, ["e"], "Eight Chain 4")[:2] == (8, 12)


def test_drei_mal():
    assert calc.repeat_factor("Circulate 3 Times") == 3
    assert calc.repeat_factor("Circulate Three Times") == 3


def test_kombination_passende_chart_und_laengste_zuerst():
    t = mini(_row("a+b", beats=4, chart="MS"), _row("a+b", beats=6, chart="Plus"))
    assert lb(t, ["a", "b"], "x", chart="Plus")[:2] == (6, 6)
    t = mini(_row("a+b", beats=3), _row("a+b+c", beats=10), _row("c", beats=1))
    assert lb(t, ["a", "b", "c"], "x")[:2] == (10, 10)


def test_zwei_kombinationen_in_einer_zeile():
    t = mini(_row("a+b", beats=3), _row("c+d", beats=5),
             _row("c", beats=100), _row("d", beats=100))
    assert lb(t, ["a", "b", "c", "d"], "x")[:2] == (8, 8)


def test_zuschlag_auf_denselben_call():
    # plus_call mit zwei Zeilen: Zuschlag auf die Basis-Zeile; der folgende Call zaehlt weiter
    t = mini(_row("x", beats=5, std="1"), _row("x", typ="plus_call", beats=2, regel="ss"),
             _row("y", beats=1))
    assert lb(t, ["x", "y"], "Heads X")[:2] == (8, 8)


def test_konzept_mit_mehreren_zeilen_bleibt_huelle():
    t = mini(_row("concept_y", typ="call_plus", beats=2, std="1"),
             _row("concept_y", beats=9, regel="home"), _row("z", beats=4))
    assert lb(t, ["concept_y", "z"], "Z")[:2] == (6, 6)


def test_call_plus_bindet_vor_max():
    # max(4, 1 + 2) = 4; andersherum waere es max(4, 1) + 2 = 6
    t = mini(_row("m", typ="max", beats=4), _row("p", typ="call_plus", beats=2),
             _row("b", beats=1))
    assert lb(t, ["m", "p", "b"], "x")[:2] == (4, 4)


def test_ampel_grenzen():
    B = calc.Beats
    assert calc.traffic_light(B(64, 64)) == calc.GREEN
    assert calc.traffic_light(B(65, 65)) == calc.YELLOW
    assert calc.traffic_light(B(68, 68)) == calc.YELLOW


def test_abweichung_grenzen_und_ohne_wert():
    b = calc.Beats(6, 8)
    assert calc.deviation(b, 6) == 0 and calc.deviation(b, 8) == 0
    assert calc.deviation(b, None) == 0
    assert calc.deviation(calc.Beats(6, 8, frozenset({calc.TAMINATIONS})), 20) == 0
