"""intern#320: Zielberechnung fuer "Go To Playlist Song" (Qt-frei)."""
import pytest

import playlist_navigation as pn


F, T = False, True


@pytest.mark.parametrize("played, current, target, mark, want", [
    # Next unplayed
    ([F, F, F], 0, pn.NEXT_UNPLAYED, True, 1),
    ([F, T, F], 0, pn.NEXT_UNPLAYED, True, 2),     # gespielte ueberspringen
    ([F, T, T], 0, pn.NEXT_UNPLAYED, True, -1),    # nichts mehr offen
    ([F, F], 1, pn.NEXT_UNPLAYED, True, -1),       # Ende
    # Next (auch gespielte)
    ([F, T, F], 0, pn.NEXT, True, 1),
    ([F, F], 1, pn.NEXT, True, -1),
    # Previous: auch gespielte, keine Ruecknahme
    ([T, T, F], 2, pn.PREVIOUS, False, 1),
    ([F, F], 0, pn.PREVIOUS, False, -1),           # Anfang
    # First / Last
    ([T, F, F], 2, pn.FIRST, False, 0),
    ([F, F], 0, pn.FIRST, False, -1),              # steht schon vorn
    ([F, F, F], 0, pn.LAST, False, 2),
    ([F, F, F], 2, pn.LAST, False, -1),            # steht schon hinten
    # First unplayed
    ([T, T, F, F], 3, pn.FIRST_UNPLAYED, False, 2),
    ([T, F, F], 1, pn.FIRST_UNPLAYED, True, 2),    # aktueller wird markiert
    ([T, F, F], 1, pn.FIRST_UNPLAYED, False, -1),  # aktueller ist das Ziel
    ([T, T], 0, pn.FIRST_UNPLAYED, False, -1),
])
def test_resolve_target(played, current, target, mark, want):
    assert pn.resolve_target(played, current, target, mark_current=mark) == want


@pytest.mark.parametrize("target, want", [
    (pn.NEXT_UNPLAYED, -1), (pn.NEXT, -1), (pn.PREVIOUS, -1),
    (pn.FIRST, 0), (pn.FIRST_UNPLAYED, 1), (pn.LAST, 2),
])
def test_aktueller_song_nicht_in_playlist(target, want):
    assert pn.resolve_target([T, F, F], -1, target) == want


def test_leere_playlist_und_unbekanntes_ziel():
    assert pn.resolve_target([], 0, pn.FIRST) == -1
    assert pn.resolve_target([F, F], 0, "Sideways") == -1


@pytest.mark.parametrize("target, mark, want", [
    (pn.NEXT_UNPLAYED, pn.MARK_AUTO, True),
    (pn.NEXT, pn.MARK_AUTO, True),
    (pn.PREVIOUS, pn.MARK_AUTO, False),
    (pn.FIRST, pn.MARK_AUTO, False),
    (pn.FIRST_UNPLAYED, pn.MARK_AUTO, False),
    (pn.LAST, pn.MARK_AUTO, False),
    (pn.PREVIOUS, pn.MARK_YES, True),
    (pn.NEXT, pn.MARK_NO, False),
])
def test_should_mark_played(target, mark, want):
    assert pn.should_mark_played(target, mark) is want


def test_action_ist_registriert(tmp_path):
    from rule_definitions import register_v1_definitions
    from rule_engine import RuleEngine
    eng = RuleEngine(str(tmp_path))
    register_v1_definitions(eng)
    info = eng.registry.actions["playlist_goto"]
    assert info.group == "Workflow"
    assert info.params_schema["target"]["choices"] == pn.TARGETS
    assert info.params_schema["mark_played"]["default"] == pn.MARK_AUTO
    assert "auto_advance" in eng.registry.actions       # bleibt sichtbar
    eng.close()
