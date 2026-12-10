"""Lokations-Gruppe im Player (intern#309): was auf den Lokations-Buttons steht."""
from caddy.locations.location_group import location_group_segments

# (id, code, label, sort_order, target_duration_min, sequence_limit_to)
PROGRAMS = [
    (1, "B1", "Basic 1", 1, 0, 10.9),
    (2, "MS", "Mainstream", 2, 0, 30.9),
    (3, "PL", "Plus", 3, 0, 40.9),
]


def test_einzelne_lokation_hat_keine_teile():
    assert location_group_segments([(5, "Club")], PROGRAMS, {5: [2]}, 5) == []


def test_aktive_lokation_ausserhalb_der_gruppe_hat_keine_teile():
    rows = [(5, "Club Class"), (6, "Club MS")]
    assert location_group_segments(rows, PROGRAMS, {}, 9) == []


def test_zweier_gruppe_zeigt_obersten_code_und_aktiven_teil():
    rows = [(5, "Club Class"), (6, "Club MS")]
    segs = location_group_segments(rows, PROGRAMS, {5: [1], 6: [1, 2]}, 6)
    assert [s.label for s in segs] == ["B1", "MS"]
    assert [s.is_active for s in segs] == [False, True]
    assert segs[1].codes == ("B1", "MS")


def test_aktiver_teil_zeigt_die_sitzungswahl():
    rows = [(5, "Club Class"), (6, "Club MS")]
    segs = location_group_segments(rows, PROGRAMS, {5: [1], 6: [2]}, 6,
                         session_program_ids=[2, 3])
    assert [s.label for s in segs] == ["B1", "PL"]


def test_doppelter_code_zeigt_lokationsnamen():
    rows = [(5, "Club A"), (6, "Club B"), (7, "Club C")]
    segs = location_group_segments(rows, PROGRAMS, {5: [2], 6: [2], 7: [3]}, 5)
    assert [s.label for s in segs] == ["Club A", "Club B", "PL"]


def test_lokation_ohne_programm_zeigt_namen():
    rows = [(5, "Club Class"), (6, "Club MS")]
    segs = location_group_segments(rows, PROGRAMS, {6: [2]}, 6)
    assert [s.label for s in segs] == ["Club Class", "MS"]
