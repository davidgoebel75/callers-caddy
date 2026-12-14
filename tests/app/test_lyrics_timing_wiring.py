"""Verdrahtung der Timing-Parameter im Live-Apply von main.py (Review #223).

"Textsprung timen", "Texttausch timen" und "Lesebalken timen" wirken ohne
Neustart, weil _on_settings_applied fuer jeden der drei Schluessel die
Timing-Werte im Lyric-Fenster neu laedt. Fehlt ein Schluessel in der Liste,
schlaegt dieser Test fehl.
"""
from types import SimpleNamespace

import pytest

import main

W = main.P29MainWindow


class _Fenster:
    _on_settings_applied = W._on_settings_applied

    def __init__(self):
        self._settings = SimpleNamespace(value=lambda key, default="": "3")
        self.reloads = 0
        self.lyrics_widget = SimpleNamespace(
            reload_timing_settings=self._reload,
            apply_size_settings=lambda settings, keys: None)

    def _reload(self):
        self.reloads += 1


@pytest.mark.parametrize("key", [
    "lyrics/text_jump_offset",
    "lyrics/dynamic_swap_offset",
    "lyrics/reading_band_offset",
])
def test_timing_schluessel_laedt_ohne_neustart(key):
    f = _Fenster()
    f._on_settings_applied([key])
    assert f.reloads == 1
