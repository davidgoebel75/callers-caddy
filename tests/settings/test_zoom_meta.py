"""Zoom-Grenzen im Einstellungsdialog = Zoom-Grenzen des Fensters.

Spinbox (SETTINGS_META) und Fenster (Strg+Mausrad, Knoepfe) setzen denselben
INI-Wert. Weichen Minimum, Maximum oder Schritt ab, zeigt der Dialog Werte, die
das Fenster nie erreicht oder still abschneidet. Die Paarung stand bisher nur
als Kommentar im Code.
"""
import pytest

from notes_widget import NotesWidget
from sequences_widget import SequencesWidget
from settings_dialog import SETTINGS_META
from songdata_widget import SongListWidget


@pytest.mark.parametrize("key, widget", [
    ("sequences/zoom_pct", SequencesWidget),
    ("notes/zoom_pct", NotesWidget),
    ("songlist/zoom_pct", SongListWidget),
])
def test_zoom_grenzen_wie_im_fenster(key, widget):
    meta = SETTINGS_META[key]
    assert (meta["min"], meta["max"], meta["step"]) == (
        widget._ZOOM_MIN, widget._ZOOM_MAX, widget._ZOOM_STEP)
