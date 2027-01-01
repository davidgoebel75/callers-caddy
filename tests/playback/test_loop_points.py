"""Loop-In und Loop-Out gemeinsam setzen (intern#327)."""
import threading

import numpy as np
import pytest

from audio_engine import AudioEngine

SR = 1000


@pytest.fixture
def engine():
    eng = AudioEngine()
    eng.sample_rate = SR
    eng.audio_data = np.zeros((100 * SR, 2), np.float32)
    eng._loop_in, eng._loop_out = 30 * SR, 60 * SR
    return eng


@pytest.mark.parametrize("neu, erwartet", [
    ((80, 90), (80, 90)),        # ganz hinter dem alten Loop
    ((5, 20), (5, 20)),          # ganz davor
    ((60, 90), (60, 90)),        # schliesst genau an
    ((20, 70), (20, 70)),
    ((-3, 120), (0, 100)),       # an den Songgrenzen gekappt
    ((50, 40), (50, 51)),        # verdreht: mindestens 1 s wie bisher
    ((100, 100), (99, 100)),     # am Songende bleibt 1 s
])
def test_beide_punkte_nur_gegeneinander_geprueft(engine, neu, erwartet):
    engine.set_loop_points(*neu)
    assert (engine.loop_in_seconds, engine.loop_out_seconds) == erwartet


def test_ohne_song_passiert_nichts():
    eng = AudioEngine()
    eng.set_loop_points(5, 10)
    assert (eng._loop_in, eng._loop_out) == (0, 0)


def test_beat_snap_hinter_dem_alten_loop(engine):
    """Der Snap liest In/Out selbst; hier liegt der naechste Beat fuer In
    hinter dem alten Loop-Out."""
    engine._loop_in, engine._loop_out = 58 * SR, 59 * SR
    engine.snap_loop_to_beats(np.array([10.0, 61.0, 63.0]))
    assert (engine.loop_in_seconds, engine.loop_out_seconds) == (61.0, 63.0)


def test_setzen_waehrend_der_feeder_laeuft_haengt_ihn_nicht_auf(engine):
    """Ein Vorschlag ganz hinter dem Loop kommt genau vor dem Ruecksprung:
    Ohne Lock springt der Feeder endlos auf 80 s und prueft gegen 60 s."""
    setter = threading.Thread(target=engine.set_loop_points, args=(80, 90))

    class Stretcher:
        fed = calls = 0

        def input_available(self):
            self.calls += 1
            if self.calls == 1:
                setter.start()
                setter.join(0.2)     # mit Lock wartet der Setter hier
            assert self.calls < 1000, "Feeder haengt"
            return self.fed

        def feed(self, chunk):
            self.fed += len(chunk)

    engine.stretcher = Stretcher()
    engine._loop_active = True
    engine._feed_pos = 60 * SR
    with engine._lock:               # wie _feeder_loop()
        engine._feed_stretcher()
    setter.join(5)
    assert not setter.is_alive()
    assert 30 * SR < engine._feed_pos <= 60 * SR
    assert (engine.loop_in_seconds, engine.loop_out_seconds) == (80, 90)
