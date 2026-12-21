"""intern#320: Song-Wechsel waehrend einer Loop-Finder-Audition.

Ein neuer Song beendet den laufenden ohne song_stopped. Was
_trigger_song_stopped sonst aufraeumt, muss beim Laden trotzdem passieren:
sonst bleiben die Rules fuer den neuen Song gesperrt.
"""
import inspect
import types

import pytest

from rule_engine import RuleEngine


@pytest.fixture
def engine(tmp_path):
    eng = RuleEngine(str(tmp_path))
    yield eng
    eng.close()


def _win(engine, in_audition):
    return types.SimpleNamespace(rule_engine=engine, _was_playing=True,
                                 _in_audition=in_audition,
                                 _break_music_suppress_feedback=True)


def _reset(win):
    import main
    main.P29MainWindow._reset_song_end_detection(win)


def test_laden_beendet_loop_finder_audition(engine):
    engine.suspend("loop_finder_audition")
    win = _win(engine, in_audition=True)
    _reset(win)
    assert win._was_playing is False
    assert not engine.is_suspended
    assert win._in_audition is False
    assert win._break_music_suppress_feedback is False


def test_anderer_suspend_bleibt(engine):
    """Wartemusik-Sperre gehoert nicht zum Song-Wechsel."""
    engine.suspend("break_music")
    win = _win(engine, in_audition=False)
    _reset(win)
    assert engine.is_suspended_for("break_music")


def test_player_audition_bleibt(engine):
    """Player-Audition (BL-074) ohne Suspend ueberdauert das Laden."""
    win = _win(engine, in_audition=True)
    _reset(win)
    assert win._in_audition is True


def test_ohne_rule_engine():
    """on_before_load ist vor der Rule-Engine verdrahtet."""
    win = types.SimpleNamespace(_was_playing=True, _in_audition=False,
                                _break_music_suppress_feedback=True)
    _reset(win)
    assert win._was_playing is False


def test_verdrahtet_vor_jedem_laden():
    import main
    src = inspect.getsource(main.P29MainWindow.__init__)
    assert "self.player.on_before_load = self._reset_song_end_detection" in src
