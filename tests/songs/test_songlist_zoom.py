"""Schriftgroesse der Songliste (intern#322): Strg+Mausrad, Strg+0, INI, Skin."""
import inspect
from types import SimpleNamespace

import pytest
from PySide6.QtCore import QPoint, QPointF, QSettings, Qt
from PySide6.QtGui import QWheelEvent
from PySide6.QtWidgets import QApplication

import main
from song_db import Song, SongDatabase
from songdata_widget import SongListWidget

KEY = "songlist/zoom_pct"


@pytest.fixture
def ini(tmp_path):
    return QSettings(str(tmp_path / "t.ini"), QSettings.IniFormat)


@pytest.fixture
def liste(keep, tmp_path, ini):
    db = keep(SongDatabase(str(tmp_path / "t.db")))

    def _neu():
        w = keep(SongListWidget(db, pl_dir=str(tmp_path), settings=ini))
        w._all_songs = [Song(id=n, filename=f"{n}.mp3", title=f"Song {n}") for n in range(1, 4)]
        w._apply_filter()
        w.show()
        return w
    return _neu


def _wheel(w, delta, mods=Qt.ControlModifier):
    vp = w.table.viewport()
    pos = QPointF(5, 5)
    QApplication.sendEvent(vp, QWheelEvent(
        pos, QPointF(vp.mapToGlobal(pos.toPoint())), QPoint(), QPoint(0, delta),
        Qt.NoButton, mods, Qt.NoScrollPhase, False))


def _font_px(w):
    w.table.ensurePolished()
    return w.table.font().pixelSize()


def test_strg_mausrad_vergroessert_schrift_und_zeilen_und_merkt_es(liste, ini):
    w = liste()
    hoehe = w.table.rowHeight(0)
    for _ in range(5):
        _wheel(w, 120)
    assert w._zoom_pct == 150
    assert _font_px(w) == round(13 * 1.5)
    assert w.table.rowHeight(0) == round(hoehe * 1.5)      # auch vorhandene Zeilen
    w._apply_filter()
    assert w.table.rowHeight(0) == round(hoehe * 1.5)      # und neu aufgebaute
    assert int(ini.value(KEY)) == 150
    assert liste()._zoom_pct == 150                        # naechster Start


def test_mausrad_ohne_strg_zoomt_nicht(liste, ini):
    w = liste()
    _wheel(w, 120, Qt.NoModifier)
    assert w._zoom_pct == 100
    assert not ini.contains(KEY)


@pytest.mark.parametrize("delta, grenze", [(120, 200), (-120, 70)])
def test_grenzen_und_zeile_fasst_die_schrift(liste, delta, grenze):
    w = liste()
    for _ in range(20):
        _wheel(w, delta)
    assert w._zoom_pct == grenze
    assert w.table.rowHeight(0) >= w.table.fontMetrics().height()


def test_100_prozent_ist_wieder_der_ausgangszustand(liste, ini):
    w = liste()
    hoehe = w.table.rowHeight(0)
    _wheel(w, 120)
    w._zoom_to(100)
    assert w.table.styleSheet() == ""
    assert w.table.rowHeight(0) == hoehe
    assert int(ini.value(KEY)) == 100


def _lang(liste):
    """Liste mit 300 Songs, zum Scrollen."""
    w = liste()
    w.resize(500, 600)
    w._all_songs = [Song(id=n, filename=f"{n}.mp3", title=f"Song {n:03}") for n in range(1, 301)]
    w._apply_filter()
    QApplication.processEvents()
    return w


def test_scrollbereich_waechst_mit(liste):
    """Der Balken behielt sein altes Ende. Der erste Zoom stimmte zufaellig (Qt
    baut wegen des StyleSheets neu auf), erst die folgenden blieben stehen."""
    w = _lang(liste)
    bar = w.table.verticalScrollBar()
    for pct in (150, 200, 70, 100):
        w._zoom_to(pct)
        QApplication.processEvents()
        sichtbar = w.table.viewport().height() // w.table.rowHeight(0)
        assert bar.maximum() == 300 - sichtbar, pct
        bar.setValue(bar.maximum())
        letzte = w.table.visualItemRect(w.table.item(299, 0))
        assert letzte.bottom() <= w.table.viewport().height(), pct


def test_zoomen_haelt_die_gescrollte_stelle(liste):
    """Qt behielt den Pixel-Versatz: Aus Zeile 100 oben wurde beim Zoomen Zeile 66."""
    w = _lang(liste)
    bar = w.table.verticalScrollBar()
    bar.setValue(100)
    for schritt in [120] * 5 + [-120] * 8:
        _wheel(w, schritt)
        QApplication.processEvents()
        assert (w.table.rowAt(2), bar.value()) == (100, 100), w._zoom_pct
    w._zoom_to(100)
    QApplication.processEvents()
    assert w.table.rowAt(2) == 100


def test_kaputter_ini_wert_faellt_auf_100(liste, ini):
    ini.setValue(KEY, "gross")
    assert liste()._zoom_pct == 100


def test_skin_wechsel_nimmt_neue_basisgroesse_und_behaelt_zoom(liste):
    w = liste()
    w.set_zoom(150)
    w.update_skin(SimpleNamespace(font_size="16px"))
    assert w._zoom_pct == 150
    assert _font_px(w) == 24


def test_einstellungsdialog_wirkt_sofort(liste, ini):
    w = liste()
    ini.setValue(KEY, 130)
    main.P29MainWindow._on_settings_applied(
        SimpleNamespace(_settings=ini, song_list=w), [KEY])
    assert w._zoom_pct == 130


def test_hauptfenster_reicht_den_skin_durch():
    """Beim Aufbau und beim Skin-Wechsel; ohne die Zeilen bliebe die Basis 13 px."""
    zeile = "self.song_list.update_skin(self.skin_mgr)"
    assert zeile in inspect.getsource(main.P29MainWindow._apply_skin)
    assert inspect.getsource(main.P29MainWindow).count(zeile) == 2
