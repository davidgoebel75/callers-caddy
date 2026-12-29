"""Manuelles Play waehrend der Pause (intern#130).

Startet der Caller waehrend der Pause von Hand einen Song, ist die Pause
vorbei (Entscheidung David): Wartemusik-Zustand verwerfen (nichts stoppen,
nichts nachladen), Pausen-Uhr zuruecksetzen, 'break_finished' feuert NICHT.
Gilt auch ohne Wartemusik. Ohne Eingriff bleibt alles wie bisher.

Geprueft werden die echten Methoden von P29MainWindow auf einem schlanken
Ersatzfenster (ohne Audio, DB und Docks).
"""
from types import SimpleNamespace

import pytest
from PySide6.QtCore import QCoreApplication

import main
from caddy.playback.side_playback import (
    BREAK_MUSIC, LOOP_FINDER_AUDITION, LYRIC_SYNC, PLAYER_AUDITION, Enter, Leave,
    SidePlaybackState, reduce,
)

W = main.P29MainWindow


def _modus(*aktionen):
    """Zustand der Nebenwiedergabe nach den Aktionen (ohne Rule-Engine)."""
    state = SidePlaybackState()
    for aktion in aktionen:
        state, _ = reduce(state, aktion)
    return state

PAUSEN_SONG = 1        # laeuft als Wartemusik
VOR_DER_PAUSE = 2      # war vor der Pause geladen
VON_HAND = 3           # vom Caller waehrend der Wartemusik gestartet


class _Sitzung:
    """Fake der aktuellen Sitzung: kein QObject (Windows-Crash-Falle), nur song/set_song."""

    def __init__(self, song=None, **kw):
        self.song = song
        self.__dict__.update(kw)

    def set_song(self, song):
        self.song = song


class _Rules:
    def __init__(self):
        self.gesperrt = {"break_music"}
        self.trigger = []

    def suspend(self, grund):
        self.gesperrt.add(grund)

    def resume(self, grund):
        self.gesperrt.discard(grund)

    def fire_trigger(self, name, **_kw):
        self.trigger.append(name)


class _Fenster:
    _end_break_on_manual_play = W._end_break_on_manual_play
    _leave_break_music = W._leave_break_music
    _on_break_stop_last = W._on_break_stop_last
    _on_break_finished = W._on_break_finished
    _dispatch_side_playback = W._dispatch_side_playback
    _break_music_active = W._break_music_active

    def __init__(self):
        # Zustand wie direkt nach _on_break_play_last
        self._side_playback = _modus(Enter(BREAK_MUSIC))
        self._break_music_song_id = PAUSEN_SONG
        self._pre_break_song_id = VOR_DER_PAUSE
        self._break_music_timer = None
        self._was_playing = True
        self.session = _Sitzung(SimpleNamespace(id=PAUSEN_SONG))
        self.rule_engine = _Rules()
        self.gestoppt = []
        self.engine = SimpleNamespace(stop=lambda: self.gestoppt.append(
            self.session.song.id))
        self.pausen_uhr_beendet = []
        self.break_widget = SimpleNamespace(
            set_music_stopped=lambda: None,
            end_break=lambda: self.pausen_uhr_beendet.append(True))
        self.nachgeladen = []

    def _restore_pre_break_song(self):
        song_id, self._pre_break_song_id = self._pre_break_song_id, None
        if song_id:
            self.nachgeladen.append(song_id)
            self.session.set_song(SimpleNamespace(id=song_id))


@pytest.fixture
def fenster(qapp):
    return _Fenster()


def _pausenende(fenster):
    fenster._on_break_finished()
    QCoreApplication.processEvents()   # break_finished wird deferred gefeuert


def test_manuelles_play_beendet_die_pause(fenster):
    fenster.session.set_song(SimpleNamespace(id=VON_HAND))
    fenster._end_break_on_manual_play()
    # Historie und Rules gelten sofort wieder fuer den neuen Song
    assert fenster._side_playback.logs_history
    assert "break_music" not in fenster.rule_engine.gesperrt
    assert not fenster._break_music_active
    # nichts gestoppt, nichts nachgeladen, Pausen-Uhr zurueckgesetzt
    assert fenster.gestoppt == []
    assert fenster.nachgeladen == []
    assert fenster.session.song.id == VON_HAND
    assert fenster.pausen_uhr_beendet == [True]
    # break_finished feuert nicht (abgebrochen, nicht abgelaufen)
    QCoreApplication.processEvents()
    assert fenster.rule_engine.trigger == []


def test_manuelles_play_ohne_wartemusik_beendet_die_pause(fenster):
    fenster._side_playback = SidePlaybackState()
    fenster._break_music_song_id = None
    fenster._pre_break_song_id = None
    fenster.session.set_song(SimpleNamespace(id=VON_HAND))
    fenster._end_break_on_manual_play()
    assert fenster.pausen_uhr_beendet == [True]
    assert fenster.gestoppt == [] and fenster.nachgeladen == []


@pytest.mark.parametrize("aktionen", [
    (Enter(PLAYER_AUDITION),),
    (Enter(PLAYER_AUDITION), Leave(PLAYER_AUDITION)),
    (Enter(LYRIC_SYNC),),
], ids=["Vorhoeren", "Vorhoeren-Lauf", "Sync-Modus"])
def test_vorhoeren_beendet_die_pause_nicht(fenster, aktionen):
    """Audition bzw. Testlauf (Loop-Finder, Sync-Modus, ZIP-Vorhoeren) ohne
    Wartemusik ist kein manuelles Play."""
    fenster._side_playback = _modus(*aktionen)
    fenster.session.set_song(SimpleNamespace(id=VON_HAND))
    fenster._end_break_on_manual_play()
    assert fenster.pausen_uhr_beendet == []


def test_ohne_eingriff_wie_bisher(fenster):
    _pausenende(fenster)
    assert fenster.gestoppt == [PAUSEN_SONG]
    assert fenster.nachgeladen == [VOR_DER_PAUSE]
    assert not fenster._break_music_active
    assert "break_music" not in fenster.rule_engine.gesperrt
    assert fenster.rule_engine.trigger == ["break_finished"]


def test_wartemusik_stopp_beendet_auch_ein_vorhoeren(fenster):
    """Nach dem Stopp kommt kein Song-Ende mehr, das die Loop-Finder-Sperre
    freigibt."""
    fenster._dispatch_side_playback(Enter(LOOP_FINDER_AUDITION))
    fenster._on_break_stop_last()
    assert fenster.rule_engine.gesperrt == set()
    assert fenster._side_playback == SidePlaybackState()


def test_play_der_wartemusik_selbst_aendert_nichts(fenster):
    fenster._end_break_on_manual_play()
    assert fenster._break_music_active
    assert fenster._pre_break_song_id == VOR_DER_PAUSE
    assert "break_music" in fenster.rule_engine.gesperrt
    assert fenster.pausen_uhr_beendet == []


def test_pausen_uhr_end_break_setzt_zurueck_ohne_finished(keep):
    from caddy.breaks.break_clock import BreakState
    from caddy.breaks.break_widget import BreakWidget
    w = keep(BreakWidget())
    fertig = []
    w.on_break_finished = lambda: fertig.append(1)
    assert not w.end_break()                 # laeuft nicht -> nichts zu tun
    w.start_break(120)
    assert w.end_break()
    assert w.state == BreakState(total=120, remaining=120)
    assert fertig == []
