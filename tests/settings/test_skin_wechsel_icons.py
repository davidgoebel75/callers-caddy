"""Skin-Wechsel in der laufenden App: Icons auf Knoepfen im Lyrics- und
Sequenzen-Fenster bekommen die neuen Farben (intern#313, Review PR 269).

Vorher blieben sie in den Farben des alten Skins stehen: Stift und Spiegeln
standen nach dem Wechsel von Win11 zu Winter dunkel auf dunkel.
"""
from unittest.mock import MagicMock

import pytest
from PySide6.QtCore import QSettings
from PySide6.QtGui import QIcon
from PySide6.QtWidgets import QAbstractButton, QLineEdit

from skin_manager import SkinManager
from test_skin_contrast import SRC_DIR, contrast

_SKINS = SkinManager(SRC_DIR).list_skins()
_MODES = [(m, s) for m in (QIcon.Mode.Normal, QIcon.Mode.Disabled)
          for s in (QIcon.State.Off, QIcon.State.On)]


def _load(name):
    mgr = SkinManager(SRC_DIR)
    assert mgr.load(name)
    return mgr


def _lyrics(mgr, tmp_path, keep):
    from lyrics_widget import LyricsWidget
    from path_manager import PathManager
    ini = QSettings(str(tmp_path / "w.ini"), QSettings.IniFormat)
    return keep(LyricsWidget(PathManager(ini), skin_mgr=mgr))


def _sequences(mgr, tmp_path, keep):
    from sequences_widget import SequencesWidget
    from song_db import SongDatabase
    db = keep(SongDatabase(str(tmp_path / f"{mgr.color('window_bg')[1:]}.db")))
    return keep(SequencesWidget(db, skin_mgr=mgr))


def _images(widget):
    # Die Loeschen-Knoepfe in Eingabefeldern malt Qt selbst
    return [[b.icon().pixmap(36, 36, *ms).toImage() for ms in _MODES]
            for b in widget.findChildren(QAbstractButton)
            if not b.icon().isNull() and not isinstance(b.parent(), QLineEdit)]


def _solid(icon, mode, state=QIcon.State.Off):
    img = icon.pixmap(36, 36, mode, state).toImage()
    return {img.pixelColor(x, y).name() for x in range(img.width())
            for y in range(img.height()) if img.pixelColor(x, y).alpha() == 255}


@pytest.mark.parametrize("build, count", [(_lyrics, 11), (_sequences, 5)])
@pytest.mark.parametrize("old, new", [("win11", "winter-is-coming"),
                                      ("winter-is-coming", "light")])
def test_wechsel_sieht_aus_wie_frisch_gestartet(qapp, keep, tmp_path, build, count, old, new):
    # Erst den alten Skin malen: der Icon-Cache liegt fuer alle im selben Ordner
    mgr = _load(old)
    widget = build(mgr, tmp_path, keep)
    before = _images(widget)
    assert mgr.load(new)
    widget.apply_skin(mgr)
    fresh = build(_load(new), tmp_path, keep)
    after = _images(widget)
    assert len(after) == count
    assert after == _images(fresh)
    assert all(a != b for a, b in zip(after, before))


def test_wechsel_im_bearbeiten_modus_behaelt_die_diskette(qapp, keep, tmp_path):
    from ui_helpers import toggle_icon
    mgr = _load("win11")
    w = _lyrics(mgr, tmp_path, keep)
    path = tmp_path / "a.html"
    path.write_text("<p>Text</p>", encoding="utf-8")
    w._current_path = str(path)
    w._enter_edit_mode()
    assert w._edit_mode
    assert mgr.load("winter-is-coming")
    w.apply_skin(mgr)

    def image(icon):
        return icon.pixmap(36, 36, QIcon.Mode.Normal, QIcon.State.On).toImage()
    assert image(w._btn_edit.icon()) == image(toggle_icon(mgr, "save.svg"))
    w._leave_edit_mode_silent()
    assert image(w._btn_edit.icon()) == image(toggle_icon(mgr, "pencil.svg"))


def test_main_reicht_den_wechsel_an_beide_fenster_weiter(qapp):
    import main
    window = MagicMock()
    window.skin_mgr = _load("win11")
    before = qapp.styleSheet()
    try:
        assert main.P29MainWindow._apply_skin(window, "winter-is-coming")
    finally:
        qapp.setStyleSheet(before)
    window.lyrics_widget.apply_skin.assert_called_once_with(window.skin_mgr)
    window.sequences_widget.apply_skin.assert_called_once_with(window.skin_mgr)


@pytest.mark.parametrize("name", _SKINS)
def test_deaktiviertes_icon_wie_die_deaktivierte_schrift(qapp, name):
    from ui_helpers import button_icon
    mgr = _load(name)
    icon = button_icon(mgr, "pencil.svg")
    assert _solid(icon, QIcon.Mode.Normal) == {mgr.color("icon_color").lower()}
    assert _solid(icon, QIcon.Mode.Disabled) == {mgr.color("muted_text").lower()}


def test_deaktiviertes_icon_in_winter_lesbar():
    mgr = _load("winter-is-coming")
    assert contrast(mgr.color("muted_text"), mgr.color("muted_bg")) >= 3.0


def test_ohne_skin_ersatztext(qapp, keep, tmp_path):
    w = _lyrics(None, tmp_path, keep)
    assert (w._btn_edit.text(), w._btn_zoom_in.text(), w._btn_invert.text()) == ("✎", "+", "⇄")
