"""intern#320: Song-Wechsel waehrend einer Loop-Finder-Audition.

Ein neuer Song beendet den laufenden ohne song_stopped. Was
_trigger_song_stopped sonst aufraeumt, muss beim Laden trotzdem passieren:
sonst bleiben die Rules fuer den neuen Song gesperrt.
"""
import inspect

import pytest

import main
from caddy.playback.side_playback import (
    BREAK_MUSIC, FEEDBACK, LOOP_FINDER_AUDITION, PLAYER_AUDITION, SONG_STOPPED,
    Enter, Leave, SidePlaybackState, SongStopped,
)
from rule_engine import RuleEngine


@pytest.fixture
def engine(tmp_path):
    eng = RuleEngine(str(tmp_path))
    yield eng
    eng.close()


class _Fenster:
    """Echte Methoden, echter Reducer-Zustand. Mit Ersatz-Flags blieb der Test
    gruen, obwohl main.py den Zustand nicht mehr aufraeumte (PR #237)."""
    _dispatch_side_playback = main.P29MainWindow._dispatch_side_playback
    _reset_song_end_detection = main.P29MainWindow._reset_song_end_detection

    def __init__(self, engine=None):
        if engine is not None:
            self.rule_engine = engine
        self._was_playing = True
        self._side_playback = SidePlaybackState()

    def tue(self, *aktionen):
        for aktion in aktionen:
            events = self._dispatch_side_playback(aktion)
        return events


@pytest.mark.parametrize("ablauf", [
    (Enter(LOOP_FINDER_AUDITION),),
    (Enter(LOOP_FINDER_AUDITION), Leave(LOOP_FINDER_AUDITION)),
], ids=["laeuft", "gestoppt"])
def test_laden_beendet_loop_finder_vorhoeren(engine, ablauf):
    win = _Fenster(engine)
    win.tue(*ablauf)
    assert engine.is_suspended_for(LOOP_FINDER_AUDITION)
    win._reset_song_end_detection()
    assert win._was_playing is False
    assert not engine.is_suspended
    # Der neue Song endet normal: Feedback und song_stopped (Auto-Advance)
    events = win.tue(SongStopped())
    assert FEEDBACK in events and SONG_STOPPED in events


def test_vorhoeren_nach_songwechsel_sperrt_wieder(engine):
    win = _Fenster(engine)
    win.tue(Enter(LOOP_FINDER_AUDITION), Leave(LOOP_FINDER_AUDITION))
    win._reset_song_end_detection()
    win.tue(Enter(LOOP_FINDER_AUDITION))
    assert engine.is_suspended_for(LOOP_FINDER_AUDITION)
    win.tue(Leave(LOOP_FINDER_AUDITION), SongStopped())
    assert not engine.is_suspended


def test_wartemusik_sperre_bleibt_latch_geht(engine):
    """Die Sperre gehoert zur Wartemusik, der Feedback-Latch zum alten Song."""
    win = _Fenster(engine)
    win.tue(Enter(BREAK_MUSIC))
    win._reset_song_end_detection()
    assert engine.is_suspended_for(BREAK_MUSIC)
    assert FEEDBACK in win.tue(SongStopped())


def test_player_vorhoeren_bleibt(engine):
    """Player-Vorhoeren (BL-074) ohne Sperre ueberdauert das Laden."""
    win = _Fenster(engine)
    win.tue(Enter(PLAYER_AUDITION))
    win._reset_song_end_detection()
    events = win.tue(SongStopped())
    assert FEEDBACK not in events and SONG_STOPPED not in events


def test_ohne_rule_engine():
    """on_before_load ist vor der Rule-Engine verdrahtet."""
    win = _Fenster()
    win._reset_song_end_detection()
    assert win._was_playing is False


def test_verdrahtet_vor_jedem_laden():
    src = inspect.getsource(main.P29MainWindow.__init__)
    assert "self.player.on_before_load = self._reset_song_end_detection" in src


def test_zustand_steht_vor_der_verdrahtung():
    """on_before_load braucht _side_playback schon beim ersten Laden."""
    src = inspect.getsource(main.P29MainWindow.__init__)
    assert (src.index("self._side_playback = ")
            < src.index("self.player.on_before_load = "))
