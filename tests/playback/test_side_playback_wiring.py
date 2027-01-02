"""Verdrahtung der Nebenwiedergabe (intern#306).

Die echten Methoden von P29MainWindow und der Widgets laufen auf schlanken
Ersatzobjekten. Fehlt eine Enter/Leave-Zeile oder ein Callback, schlaegt der
passende Test fehl. Das Verhalten je Grund steht in test_side_playback.py.
"""
import sys
from types import MethodType, ModuleType, SimpleNamespace

import numpy as np
import pytest
import soundfile as sf

import main
import songdata_widget
from audio_engine import AudioDeviceError, AudioEngine
from caddy.playback.side_playback import SidePlaybackState
from player_widget import LoopWidget, PlayerWidget
from songdata_widget import SongDataWidget

W = main.P29MainWindow


class _Rules:
    def __init__(self):
        self.gesperrt = []
        self.trigger = []

    def suspend(self, grund):
        self.gesperrt.append(grund)

    def resume(self, grund):
        self.gesperrt.remove(grund)

    def fire_trigger(self, name, **_kw):
        self.trigger.append(name)


class _Regler:
    def __init__(self, wert):
        self.wert = wert

    def value(self):
        return self.wert

    def setValue(self, wert):
        self.wert = wert

    def blockSignals(self, _an):
        pass


class _Engine(SimpleNamespace):
    def __getattr__(self, name):      # set_*, play, stop, seek ... schlucken
        return lambda *a, **k: None


class _Fenster:
    _dispatch_side_playback = W._dispatch_side_playback
    _on_lyric_sync_mode = W._on_lyric_sync_mode
    _on_player_audition = W._on_player_audition
    _on_player_exit_audition = W._on_player_exit_audition
    _on_loop_finder_audition = W._on_loop_finder_audition
    _on_loop_finder_stop = W._on_loop_finder_stop
    _audition_zip_play = W._audition_zip_play
    _stop_zip_audition = W._stop_zip_audition
    _trigger_song_stopped = W._trigger_song_stopped
    _on_beat_snap_changed = W._on_beat_snap_changed
    _reset_song_end_detection = W._reset_song_end_detection
    _end_side_run_if_already_silent = W._end_side_run_if_already_silent
    _on_loop_finder_visibility = W._on_loop_finder_visibility
    _end_audition_run = W._end_audition_run
    _jump_and_play = W._jump_and_play
    _jump_to_time = W._jump_to_time
    _on_manual_stop = W._on_manual_stop
    _on_loop_finder_apply = W._on_loop_finder_apply
    _start_engine_directly = W._start_engine_directly
    _on_qe_play_song = W._on_qe_play_song
    _on_break_play_last = W._on_break_play_last
    _pre_play_bookkeeping = W._pre_play_bookkeeping

    def __init__(self):
        self._side_playback = SidePlaybackState()
        self.rule_engine = _Rules()
        self._was_playing = True          # der letzte Tick sah Wiedergabe
        self.loop_finder = SimpleNamespace(
            _stop_audition_timer=lambda: None,
            update_existing_marks=lambda *_a: None)
        self.song_data = SimpleNamespace(refresh_loop_values=lambda *_a: None)
        self.db = SimpleNamespace(save_playback_settings=lambda *_a, **_kw: None)
        self.dock_loop = SimpleNamespace(raise_=lambda: None)
        self.gestoppt = []
        self._settings = SimpleNamespace(
            value=lambda key, default=None, type=None: default)
        self.engine = _Engine(_output_device=None, loop_in_seconds=0.0,
                              loop_out_seconds=0.0, paused=False,
                              is_playing=lambda: False,
                              stop=lambda: self.gestoppt.append(True))
        self.player = SimpleNamespace(slider_live_volume=_Regler(100),
                                      refresh_loop_markers=lambda: None,
                                      enable_transport_if_playing=lambda: None,
                                      engine=self.engine)
        self.session = SimpleNamespace(song=SimpleNamespace(id=7),
                                       location_id=1)
        self.loop_widget = SimpleNamespace(
            chk_loop=SimpleNamespace(isChecked=lambda: False,
                                     setChecked=lambda _an: None),
            update_display=lambda: None)
        self._countdown_overlay = SimpleNamespace(hide_overlay=lambda: None)

    def _ensure_primary_channel(self):
        pass


@pytest.fixture
def fenster():
    return _Fenster()


def test_sync_modus(fenster):
    fenster._on_lyric_sync_mode(True)
    assert not fenster._side_playback.logs_history
    assert fenster.rule_engine.gesperrt == ["lyric_sync"]
    fenster._on_lyric_sync_mode(False)
    assert fenster._side_playback.logs_history
    assert fenster.rule_engine.gesperrt == []


def test_player_vorhoeren(fenster):
    fenster._on_player_audition()
    assert not fenster._side_playback.logs_history
    fenster._on_player_exit_audition()
    assert fenster._side_playback.logs_history
    fenster._trigger_song_stopped()
    assert fenster.rule_engine.trigger == []      # Vorhoeren-Lauf


def test_loop_finder_vorhoeren_sperrt_bis_song_ende(fenster):
    fenster._on_loop_finder_audition(10.0, 20.0)
    assert not fenster._side_playback.logs_history
    fenster._on_loop_finder_stop()
    assert fenster._side_playback.logs_history
    assert fenster.rule_engine.gesperrt == ["loop_finder_audition"]
    fenster._trigger_song_stopped()
    assert fenster.rule_engine.gesperrt == []
    assert fenster.rule_engine.trigger == []


def test_zip_vorhoeren(fenster):
    fenster._audition_zip_play("x.mp3")
    assert not fenster._side_playback.logs_history
    assert fenster.rule_engine.gesperrt == ["zip_audition"]
    fenster._stop_zip_audition()
    assert fenster._side_playback.logs_history
    assert fenster.rule_engine.gesperrt == []


def test_zip_stopp_ist_kein_song_ende(fenster):
    """Der Tick nach dem Stopp wertet das Ende der ZIP-Datei: kein Feedback,
    kein Auto-Advance."""
    fenster._audition_zip_play("x.mp3")
    fenster._stop_zip_audition()
    fenster._trigger_song_stopped()
    assert fenster.rule_engine.trigger == []
    fenster._trigger_song_stopped()               # naechster echter Song
    assert fenster.rule_engine.trigger == ["song_stopped"]


def test_zip_stopp_aus_der_pause_laesst_nichts_zurueck(fenster):
    fenster._audition_zip_play("x.mp3")
    fenster._was_playing = False
    fenster._stop_zip_audition()
    assert fenster._side_playback == SidePlaybackState()


def test_loop_finder_stopp_aus_der_pause_gibt_die_rules_frei(fenster):
    fenster._on_loop_finder_audition(10.0, 20.0)
    fenster._was_playing = False
    fenster._on_loop_finder_stop()
    assert fenster.rule_engine.gesperrt == []
    assert fenster._side_playback == SidePlaybackState()


def test_schliessen_beendet_auch_ein_pausiertes_vorhoeren(fenster):
    """Vorhoeren pausiert, Loop Finder zu: gestoppt, Rules frei, alter Loop."""
    fenster.engine.loop_in_seconds = 3.0
    fenster._on_loop_finder_audition(10.0, 20.0)
    fenster._was_playing = False
    gesetzt = []
    fenster.engine.set_loop_in = gesetzt.append
    fenster._on_loop_finder_visibility(False)
    assert fenster.gestoppt and gesetzt == [3.0]
    assert fenster.rule_engine.gesperrt == []


def test_songwechsel_beendet_loop_finder_vorhoeren(fenster):
    """Der neue Song zaehlt sofort, Schliessen stoppt ihn nicht."""
    fenster._on_loop_finder_audition(10.0, 20.0)
    fenster._reset_song_end_detection()
    assert fenster._side_playback.logs_history
    fenster._on_loop_finder_visibility(False)
    assert fenster.gestoppt == []


def test_geladene_datei_verwirft_gemerkten_loop(fenster):
    """Erst nach dem Laden: Schlaegt es fehl, braucht der alte Song den Loop."""
    class _Halt(Exception):
        pass

    def halt(_song_id):
        raise _Halt

    fenster._on_loop_finder_audition(10.0, 20.0)
    fenster._file_change_song_id, fenster._pending_load = 7, None
    fenster.db.get_by_id = halt
    with pytest.raises(_Halt):
        W._on_file_loaded(fenster, "neu.mp3")
    gesetzt = []
    fenster.engine.set_loop_in = gesetzt.append
    fenster._on_loop_finder_stop()
    assert gesetzt == []


def test_uebernommener_loop_bleibt_nach_dem_schliessen(fenster):
    fenster.engine.loop_in_seconds = 3.0
    fenster._on_loop_finder_audition(10.0, 20.0)
    fenster._on_loop_finder_apply(10.0, 20.0)
    gesetzt = []
    fenster.engine.set_loop_in = gesetzt.append
    fenster._on_loop_finder_visibility(False)
    assert fenster.gestoppt == [True] and gesetzt == []


def test_zweimal_vorhoeren_stellt_den_urspruenglichen_loop_her(fenster):
    gesetzt = []
    fenster.engine.loop_in_seconds = 3.0
    fenster._on_loop_finder_audition(10.0, 20.0)
    fenster.engine.loop_in_seconds = 10.0         # vom ersten Vorhoeren
    fenster._on_loop_finder_audition(30.0, 40.0)
    fenster.engine.set_loop_in = gesetzt.append
    fenster._on_loop_finder_stop()
    assert gesetzt == [3.0]


def test_stop_im_player_stellt_den_loop_sofort_wieder_her(fenster):
    """Stop im Player beendet das Vorhoeren samt Timer des Loop Finders. Ein
    spaeterer Stopp dort haelt den Song des Callers nicht mehr an."""
    gesetzt, timer_aus = [], []
    fenster.loop_finder._stop_audition_timer = lambda: timer_aus.append(True)
    fenster.engine.loop_in_seconds = 3.0
    fenster._on_loop_finder_audition(10.0, 20.0)
    fenster.engine.set_loop_in = gesetzt.append
    fenster._on_manual_stop()
    assert fenster._side_playback == SidePlaybackState()
    assert fenster.rule_engine.trigger == []
    assert gesetzt == [3.0] and timer_aus == [True]
    fenster.gestoppt.clear()
    fenster._on_loop_finder_stop()
    assert fenster.gestoppt == [] and gesetzt == [3.0]


def test_play_start_beendet_einen_liegengebliebenen_lauf(fenster):
    """Pausenende und Historie sehen den neuen Song schon ohne Altlast."""
    class _Halt(Exception):
        pass

    gesehen = []

    def pause_pruefen():
        gesehen.append(fenster._side_playback)
        raise _Halt

    fenster._on_player_audition()
    fenster._on_player_exit_audition()
    fenster._end_break_on_manual_play = pause_pruefen
    with pytest.raises(_Halt):
        fenster._pre_play_bookkeeping()
    assert gesehen == [SidePlaybackState()]
    # Warten Rules vor dem Ton, darf der Tick die Stille nicht als Song-Ende werten
    assert fenster._was_playing is False


@pytest.fixture
def spieler(fenster, tmp_path, monkeypatch):
    """Player und Hauptfenster an einer echten AudioEngine ohne Geraet. Der
    Song hat einen aktiven Loop, wie jeder Patter-Song nach dem Laden."""
    sr = 22050
    path = tmp_path / "patter.wav"
    sf.write(str(path), np.zeros((sr * 5, 2), np.float32), sr)
    engine = AudioEngine()
    monkeypatch.setattr(engine, "_ensure_stream", lambda: None)
    monkeypatch.setattr(engine, "set_output_device", lambda _dev: None)
    engine.load(str(path))
    engine.set_loop_in(2.0)
    engine.set_loop_out(4.0)
    engine.set_loop_active(True)

    def knopf():
        k = SimpleNamespace(an=False, setChecked=lambda _an: None)
        k.setEnabled = lambda an: setattr(k, "an", an)
        return k

    p = fenster.player
    p.engine = fenster.engine = engine
    p.has_file = lambda: True
    p._audition_active = False
    p.on_pause = None
    p.on_audition = fenster._on_player_audition
    p.on_exit_audition = fenster._on_player_exit_audition
    p.on_end_audition_run = fenster._end_audition_run
    p.label_status = SimpleNamespace(setText=lambda _t: None)
    p._update_timer_style = lambda: None
    for name in ("play", "pause", "stop", "fade", "audition"):
        setattr(p, f"btn_{name}", knopf())
    for name in ("_on_play", "_on_pause", "_on_audition", "_exit_audition",
                 "enable_transport_if_playing"):
        setattr(p, name, MethodType(getattr(PlayerWidget, name), p))
    p.starts = []      # (Fortsetzen?, Position, Loop-In) je Play
    p.on_play_orchestrate = lambda is_resume: p.starts.append(
        (is_resume, round(engine.get_playback_position_seconds(), 2),
         engine.loop_in_seconds))
    fenster.loop_widget.chk_loop.isChecked = lambda: True
    yield p
    engine.playing = False


FRISCH = [(False, 0.0, 2.0)]


@pytest.mark.parametrize("pausiert", [False, True], ids=["laeuft", "pausiert"])
def test_play_nach_player_vorhoeren_ist_ein_songstart(spieler, pausiert):
    """Von vorne und nicht vom Loop-In, auch aus der Pause."""
    spieler._on_audition()
    spieler.engine.seek(3.0)
    if pausiert:
        spieler._on_pause()
    spieler._on_play()
    assert spieler.starts == FRISCH


def test_play_nach_stop_im_loop_finder_vorhoeren_nimmt_den_loop_des_songs(
        fenster, spieler):
    fenster._on_loop_finder_audition(3.0, 3.5)
    spieler.engine.stop()                 # wie Stop im Player oder Fade-Ende
    fenster._trigger_song_stopped()
    spieler._on_play()
    assert spieler.starts == [(False, 2.0, 2.0)]


@pytest.mark.parametrize("vorhoeren", ["player", "loop_finder"])
def test_marker_doppelklick_nach_pausiertem_vorhoeren_startet_am_marker(
        fenster, spieler, vorhoeren):
    fenster._settings = SimpleNamespace(value=lambda _k, _d=None, type=None: 0)
    spieler.engine.play_warmup_song_seconds = lambda: 0.0
    if vorhoeren == "player":
        spieler._on_audition()
    else:
        fenster._on_loop_finder_audition(1.0, 3.0)
    spieler._on_pause()
    fenster._jump_and_play(2.5)
    assert spieler.starts == [(False, 2.5, 2.0)]
    assert fenster._side_playback == SidePlaybackState()


def test_marker_doppelklick_in_der_pause_bleibt_ein_fortsetzen(fenster, spieler):
    fenster._settings = SimpleNamespace(value=lambda _k, _d=None, type=None: 0)
    spieler.engine.play()
    spieler._on_pause()
    fenster._jump_and_play(2.5)
    assert spieler.starts == [(True, 2.5, 2.0)]


@pytest.mark.parametrize("pausiert", [False, True], ids=["laeuft", "pausiert"])
def test_play_nach_loop_finder_vorhoeren_ist_ein_songstart(fenster, spieler, pausiert):
    """Der eigene Loop ist zurueck, der Timer des Loop Finders ist aus."""
    timer_aus = []
    fenster.loop_finder._stop_audition_timer = lambda: timer_aus.append(True)
    fenster._on_loop_finder_audition(1.0, 3.0)
    if pausiert:
        spieler._on_pause()
    spieler._on_play()
    assert spieler.starts == FRISCH
    assert timer_aus == [True]


def test_play_bei_normalem_song(spieler):
    """Laeuft er, springt Play an den Anfang; pausiert setzt es fort."""
    spieler.engine.play()
    spieler.engine.seek(3.0)
    spieler._on_play()
    assert spieler.starts == []
    assert spieler.engine.get_playback_position_seconds() == 0
    spieler.engine.seek(3.0)
    spieler._on_pause()
    spieler._on_play()
    assert spieler.starts == [(True, 3.0, 2.0)]


def test_beat_snap(fenster):
    fenster._on_beat_snap_changed(True)
    assert fenster._side_playback.ignores_song_end
    fenster._on_beat_snap_changed(False)
    assert not fenster._side_playback.ignores_song_end


@pytest.mark.parametrize("spielt, pausiert, erwartet", [
    (False, False, False),      # Dialog hat die Engine gestoppt
    (True, False, True),        # Song laeuft weiter
    (False, True, True),
], ids=["gestoppt", "laeuft", "pausiert"])
def test_beat_snap_schliessen_ist_kein_song_ende(fenster, spielt, pausiert, erwartet):
    """Bliebe _was_playing an, feuerte der naechste Tick song_stopped."""
    fenster.engine.is_playing = lambda: spielt
    fenster.engine.is_paused = lambda: pausiert
    fenster._on_beat_snap_changed(True)
    assert fenster._was_playing
    fenster._on_beat_snap_changed(False)
    assert fenster._was_playing is erwartet


def test_heute_nicht_mehr_fragen_am_song_ende(fenster, monkeypatch):
    """Haken im Feedback-Dialog am Song-Ende: beim naechsten Song-Ende
    erscheint der Dialog nicht mehr."""
    gezeigt = []

    class _Dialog:
        suppress_session = True

        def __init__(self, song, *_a, **_kw):
            gezeigt.append(song.id)

        def exec(self):
            return 0

        def deleteLater(self):
            pass

    monkeypatch.setattr(main, "FeedbackDialog", _Dialog)
    fenster._settings = SimpleNamespace(
        value=lambda key, default=None, type=None:
        key == "feedback/enabled" or default)
    fenster._trigger_song_stopped()
    fenster._trigger_song_stopped()
    assert gezeigt == [7]


def test_song_ende_ohne_nebenwiedergabe_feuert(fenster):
    fenster._trigger_song_stopped()
    assert fenster.rule_engine.trigger == ["song_stopped"]


def test_hauptfenster_liest_den_reducer(quelltext):
    assert "self._side_playback.logs_history" in quelltext(W._pre_play_bookkeeping)
    assert "self._side_playback.ignores_song_end" in quelltext(W._update_all)
    # Ein Lauf, der unter Beat Snap endet, bekommt kein Song-Ende mehr
    assert quelltext.code(
        "self._dispatch_side_playback(side_playback.RunEnded())"
    ) in quelltext(W._update_all)
    assert ("self._side_playback.side_playback_besides_break"
            in quelltext(W._end_break_on_manual_play))


def test_wartemusik_ist_nebenwiedergabe(quelltext):
    """Wartemusik: nicht in die Historie, kein Feedback, Rules gesperrt."""
    assert quelltext.code(
        "self._dispatch_side_playback("
        "side_playback.Enter(side_playback.BREAK_MUSIC))"
    ) in quelltext(W._on_break_play_last)
    assert quelltext.code(
        "self._dispatch_side_playback("
        "side_playback.Leave(side_playback.BREAK_MUSIC))"
    ) in quelltext(W._leave_break_music)


def test_widgets_melden_an_das_hauptfenster(quelltext):
    src = quelltext(W)
    assert quelltext.code(
        "self.loop_widget.on_beat_snap_changed = self._on_beat_snap_changed") in src
    assert quelltext.code(
        "self.song_data.on_feedback_suppressed = lambda: "
        "self._dispatch_side_playback(side_playback.SuppressFeedbackForSession())"
    ) in src


def test_loop_widget_meldet_beat_snap_offen_und_zu(monkeypatch):
    meldungen = []

    class _Dialog:
        accepted_snap = SimpleNamespace(connect=lambda _f: None)

        def __init__(self, **_kw):
            pass

        def exec(self):
            meldungen.append("exec")

        def deleteLater(self):
            pass

    modul = ModuleType("beat_snap_dialog")
    modul.BeatSnapDialog = _Dialog
    monkeypatch.setitem(sys.modules, "beat_snap_dialog", modul)
    loop = SimpleNamespace(
        window=lambda: None, engine=None, _current_filepath="x.mp3",
        _current_bpm=120, _on_snap_applied=None,
        on_beat_snap_changed=meldungen.append)
    LoopWidget._open_snap_dialog(loop, [])
    assert meldungen == [True, "exec", False]


def test_song_data_meldet_feedback_fuer_heute_aus(monkeypatch):
    gemeldet = []

    class _Dialog:
        suppress_session = True

        def __init__(self, *_a, **_kw):
            pass

        def exec(self):
            return 0

        def deleteLater(self):
            pass

    monkeypatch.setattr(songdata_widget, "FeedbackDialog", _Dialog)
    widget = SimpleNamespace(
        _current_song=SimpleNamespace(id=7), get_location_id=lambda: 1,
        on_feedback_suppressed=lambda: gemeldet.append(True))
    SongDataWidget._on_feedback(widget)
    assert gemeldet == [True]


@pytest.mark.parametrize("weg", ["timer", "schliessen"])
def test_play_nach_pausiertem_und_beendetem_loop_finder_vorhoeren(
        fenster, spieler, weg):
    fenster._on_loop_finder_audition(3.0, 3.5)
    spieler._on_pause()
    fenster._was_playing = False          # der Tick hat die Pause gesehen
    if weg == "timer":
        fenster._on_loop_finder_stop()
    else:
        fenster._on_loop_finder_visibility(False)
    spieler._on_play()
    assert spieler.starts == [(False, 2.0, 2.0)]


def _transport(spieler):
    return [getattr(spieler, f"btn_{name}").an for name in ("pause", "stop", "fade")]


@pytest.mark.parametrize("vorher", ["gestoppt", "pausiert"])
def test_loop_finder_vorhoeren_gibt_die_player_knoepfe_frei(fenster, spieler, vorher):
    """Auch die Tastenkuerzel haengen an diesen Knoepfen (intern#328)."""
    if vorher == "pausiert":
        spieler.engine.play()
        spieler._on_pause()
    fenster._on_loop_finder_audition(1.0, 3.0)
    assert _transport(spieler) == [True, True, True]


def test_ohne_ausgabegeraet_bleiben_die_player_knoepfe_gesperrt(
        fenster, spieler, monkeypatch):
    def kein_geraet():
        raise AudioDeviceError("weg")

    monkeypatch.setattr(spieler.engine, "_ensure_stream", kein_geraet)
    fenster._on_loop_finder_audition(1.0, 3.0)
    assert _transport(spieler) == [False, False, False]


@pytest.mark.parametrize("quelle", ["quality_editor", "wartemusik"])
def test_direkt_gestartete_songs_geben_die_player_knoepfe_frei(
        fenster, spieler, monkeypatch, quelle):
    """Quality-Editor und Wartemusik starten die Engine am Player vorbei."""
    class _Timer:
        def __init__(self, _parent):
            self.timeout = SimpleNamespace(connect=lambda _f: None)

        def setSingleShot(self, _an):
            pass

        def start(self, _ms):
            pass

        @staticmethod
        def singleShot(_ms, fn):
            fn()

    monkeypatch.setattr(main, "QTimer", _Timer)
    fenster.db.get_by_id = lambda _id: SimpleNamespace(id=8, filename="x.mp3")
    fenster.paths = SimpleNamespace(find_song_file=lambda _name: "x.mp3")
    fenster.session.set_song = lambda _song: None
    fenster._flush_player_values = lambda: None
    fenster._load_known_song = lambda _id, _path: None
    fenster._last_played_song_id = lambda: 8
    fenster._break_music_timer = None
    fenster._on_break_stop_last = lambda: None
    if quelle == "quality_editor":
        fenster._on_qe_play_song(8)
    else:
        fenster._on_break_play_last(30)
    assert spieler.engine.is_playing()
    assert _transport(spieler) == [True, True, True]
