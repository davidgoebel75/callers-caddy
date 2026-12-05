"""Lesebalken und Leseposition (intern#76).

Der Lesebalken liegt auf dem Text, der gerade zu singen ist. "Textsprung timen"
(intern#115) verschiebt nur den Scroll, nicht den Balken. Die Leseposition
(lyrics/reading_position_pct, 0 % = oben, 100 % = unten) gilt mit und ohne
SyncPoints. Werte stehen im Abschnitt [lyrics] der INI.
"""
import pytest
from PySide6.QtCore import QSettings, Qt
from PySide6.QtGui import QFontMetricsF

from lyrics_widget import LyricsWidget

DUR = 180.0
ANCHOR_SEC = 60.0
ANCHOR_LINE = 100


@pytest.fixture
def ini(tmp_path):
    return QSettings(str(tmp_path / "w.ini"), QSettings.IniFormat)


@pytest.fixture
def widget(qapp, ini):
    from path_manager import PathManager
    w = LyricsWidget(PathManager(ini))
    w.resize(400, 300)
    w._browser.setPlainText("\n".join(f"Zeile {i}" for i in range(200)))
    w._lyrics_loaded = True
    w.show()
    qapp.processEvents()
    assert w._browser.verticalScrollBar().maximum() > 0
    yield w
    w.deleteLater()


def _with_anchor(w):
    block = w._browser.document().findBlockByNumber(ANCHOR_LINE)
    w._active_anchors = lambda: [(ANCHOR_SEC, block.position())]
    return w._anchor_doc_points()[0][1]      # Dokument-Y der Ankerzeile


def _band_center_on_screen(w):
    rect = w._reading_band.band_rect()
    assert rect is not None
    return rect.center().y()


def test_standardwerte(widget):
    assert widget._SYNC_ANCHOR_VIEWPORT_FRAC == pytest.approx(0.30)
    assert widget._reading_band_enabled is True
    assert widget._reading_band_height_pct == 20
    assert widget._reading_band_opacity_pct == 30


def test_einstellungen_werden_gelesen_und_begrenzt(widget, ini):
    ini.setValue("lyrics/reading_position_pct", "250")
    ini.setValue("lyrics/reading_band_enabled", "false")
    ini.setValue("lyrics/reading_band_height", "abc")
    ini.setValue("lyrics/reading_band_opacity", "55")
    widget.reload_reading_settings()
    assert widget._SYNC_ANCHOR_VIEWPORT_FRAC == 1.0
    assert widget._reading_band_enabled is False
    assert widget._reading_band_height_pct == 20      # unlesbar -> Standard
    assert widget._reading_band_opacity_pct == 55


def test_am_syncpoint_steht_der_balken_auf_der_leseposition(widget):
    y_anchor = _with_anchor(widget)
    widget._text_jump_offset = 0
    widget.update_scroll(ANCHOR_SEC, DUR)
    assert widget._band_doc_y == y_anchor
    assert abs(_band_center_on_screen(widget) - widget._read_offset()) <= 2


def test_textsprung_verschiebt_nur_den_scroll_nicht_den_balken(widget):
    y_anchor = _with_anchor(widget)
    widget._text_jump_offset = -4
    widget.update_scroll(ANCHOR_SEC, DUR)
    # Balken liegt weiter auf dem gesungenen Text ...
    assert widget._band_doc_y == y_anchor
    # ... der Scroll ist schon weiter, also steht der Balken ueber der Leseposition
    assert _band_center_on_screen(widget) < widget._read_offset() - 2


def test_ohne_syncpoints_steht_der_gesungene_text_auf_der_leseposition(widget):
    widget._active_anchors = lambda: []
    widget.update_scroll(DUR / 2, DUR)
    doc_h = widget._browser.document().size().height()
    assert widget._band_doc_y == int(doc_h / 2)
    assert abs(_band_center_on_screen(widget) - widget._read_offset()) <= 2


def test_leseposition_wirkt_auf_den_scroll(widget, ini):
    y_anchor = _with_anchor(widget)
    widget._text_jump_offset = 0
    ini.setValue("lyrics/reading_position_pct", "50")
    widget.reload_reading_settings()
    widget.update_scroll(ANCHOR_SEC, DUR)
    bar = widget._browser.verticalScrollBar()
    half = widget._browser.viewport().height() // 2
    assert abs((y_anchor - bar.value()) - half) <= 2


def test_ausgeschaltet_im_syncpoint_und_edit_modus_kein_balken(widget):
    _with_anchor(widget)
    widget.update_scroll(ANCHOR_SEC, DUR)
    assert widget._reading_band.band_rect() is not None
    widget._sync_mode = True
    assert widget._reading_band.band_rect() is None
    widget._sync_mode = False
    widget._edit_mode = True
    assert widget._reading_band.band_rect() is None
    widget._edit_mode = False
    widget._reading_band_enabled = False
    assert widget._reading_band.band_rect() is None


def test_balken_laesst_mausereignisse_durch(widget):
    assert widget._reading_band.testAttribute(
        Qt.WidgetAttribute.WA_TransparentForMouseEvents)


def test_balkenhoehe_in_prozent_der_fensterhoehe(widget):
    _with_anchor(widget)
    widget.update_scroll(ANCHOR_SEC, DUR)
    widget._reading_band_height_pct = 20
    h = widget._reading_band.height()
    assert widget._reading_band.band_rect().height() == int(h * 0.20)


# ---------------------------------------------------------------------------
# Regel David: Abschnitt = erste Zeile NACH dem Schluesselwort bis Ende der
# Zeile VOR dem naechsten Schluesselwort (nur Anzeige, SyncPoints unveraendert)
# ---------------------------------------------------------------------------

SONG = ["Titel", "OPENER", "Circle left", "Was I right", "Last line",
        "FIGURE", "Heads square thru", "Swing thru", "Promenade home"]


@pytest.fixture
def song(widget, qapp):
    widget._browser.setPlainText("\n".join(SONG))
    qapp.processEvents()
    doc = widget._browser.document()

    def pos(line):
        return doc.findBlockByNumber(line).position()

    def box(line):
        b = doc.findBlockByNumber(line)
        r = doc.documentLayout().blockBoundingRect(b)
        return r.top(), r.bottom(), r.center().y()
    return widget, pos, box


def test_anker_auf_ueberschrift_zeigt_auf_erste_textzeile(song):
    w, pos, box = song
    w._active_anchors = lambda: [(8.0, pos(1)), (60.0, pos(6))]
    ys = dict(w._anchor_doc_points())
    assert ys[8.0] == pytest.approx(box(2)[2])      # OPENER -> Mitte "Circle left"


def test_abschnittsende_zeigt_auf_unterkante_der_letzten_zeile(song):
    w, pos, box = song
    # 36 s: letzte Opener-Zeile, 37 s: FIGURE -> 36 s beendet den Abschnitt
    w._active_anchors = lambda: [(8.0, pos(1)), (36.0, pos(4)), (37.0, pos(5)),
                                 (60.0, pos(8)), (90.0, pos(3)), (120.0, pos(8))]
    ys = dict(w._anchor_doc_points())
    assert ys[36.0] == pytest.approx(box(4)[1])     # Ende von "Last line"
    assert ys[37.0] == pytest.approx(box(6)[2])     # FIGURE -> Mitte "Heads square thru"
    assert ys[90.0] == pytest.approx(box(3)[2])     # normaler Anker: Zeilenmitte


def test_letzter_anker_zeigt_auf_unterkante(song):
    w, pos, box = song
    w._active_anchors = lambda: [(8.0, pos(2)), (60.0, pos(8))]
    ys = dict(w._anchor_doc_points())
    assert ys[60.0] == pytest.approx(box(8)[1])


def test_ruecksprung_wird_vom_zitterschutz_nicht_gebremst(widget):
    """Beim Ruecksprung an den Figur-Anfang gleiten Text und Balken gemeinsam
    zurueck; der Balken bleibt dabei an der Leseposition statt zu huepfen."""
    doc = widget._browser.document()
    a = doc.findBlockByNumber(60).position()
    b = doc.findBlockByNumber(80).position()
    widget._active_anchors = lambda: [(20.0, a), (60.0, b), (61.0, a), (100.0, b)]
    widget._text_jump_offset = 0
    screen = []
    t = 58.0
    while t < 62.0:
        widget.update_scroll(t, DUR)
        screen.append(_band_center_on_screen(widget))
        t += 0.05
    steps = [abs(screen[i] - screen[i - 1]) for i in range(1, len(screen))]
    assert max(steps) <= 3


def test_grenzen_wie_im_einstellungsdialog(widget, ini):
    ini.setValue("lyrics/reading_band_height", "99")
    ini.setValue("lyrics/reading_band_opacity", "0")
    widget.reload_reading_settings()
    assert widget._reading_band_height_pct == 60
    assert widget._reading_band_opacity_pct == 5


# ---------------------------------------------------------------------------
# intern#172: Anlauf vor dem ersten SyncPoint, Weiterlaufen vor dem Ruecksprung
# ---------------------------------------------------------------------------

def test_vor_dem_ersten_syncpoint_wartet_der_balken_auf_der_ersten_textzeile(song):
    w, pos, box = song
    w._active_anchors = lambda: [(28.0, pos(4)), (60.0, pos(8))]
    w.update_scroll(0.0, DUR)
    assert w._band_doc_y == int(box(2)[2])          # Mitte "Circle left"


def test_vor_dem_ruecksprung_laeuft_der_balken_zum_abschnittsende(song):
    w, pos, box = song
    w._active_anchors = lambda: [(8.0, pos(2)), (60.0, pos(7)),
                                 (150.0, pos(6)), (170.0, pos(8))]
    geom = w._reading_geometry()
    assert geom["end_ys"][1] == pytest.approx(box(8)[1])
    # Tempo davor: Mitte Zeile 2 -> Mitte Zeile 7 in 52 s; so erreicht er das Ende
    speed = (box(7)[2] - box(2)[2]) / 52.0
    reach = 60.0 + (box(8)[1] - box(7)[2]) / speed
    w.update_scroll(reach - 0.5, DUR)
    assert w._band_doc_y > box(8)[0]                # auf "Promenade home"


def test_nach_dem_abschnittsende_wartet_der_balken_am_anfang_des_naechsten(song):
    """intern#297: Ist der Durchgang zu Ende, wartet der Balken samt Countdown
    auf der ersten Zeile des naechsten Durchgangs, nicht unten."""
    w, pos, box = song
    w._active_anchors = lambda: [(8.0, pos(2)), (60.0, pos(7)),
                                 (150.0, pos(6)), (170.0, pos(8))]
    w.update_scroll(140.0, DUR, 120.0)              # lange nach dem Abschnittsende
    assert w._band_doc_y == int(box(6)[2])          # Mitte "Heads square thru"
    w.update_scroll(147.0, DUR, 120.0)
    assert w._band_doc_y == int(box(6)[2])
    assert w._band_countdown == 6                   # Countdown laeuft dort


def test_geometrie_wird_nur_bei_aenderung_neu_gerechnet(song):
    w, pos, _box = song
    w._active_anchors = lambda: [(8.0, pos(2)), (60.0, pos(8))]
    first = w._reading_geometry()
    assert w._reading_geometry() is first
    w._active_anchors = lambda: [(9.0, pos(2)), (60.0, pos(8))]
    assert w._reading_geometry() is not first


def test_jeder_abschnitt_wird_nur_einmal_durchsucht(song):
    """Mehrere Anker im selben Abschnitt: eine Suche je Abschnitt, gleiches
    Ergebnis wie mit einer Suche je Anker (Audio-Prioritaet, Review zu #95)."""
    w, pos, _box = song
    w._active_anchors = lambda: [(8.0, pos(1)), (20.0, pos(2)), (30.0, pos(3)),
                                 (36.0, pos(4)), (37.0, pos(5)), (60.0, pos(8)),
                                 (90.0, pos(6)), (120.0, pos(8))]
    calls = []
    orig = w._section_span

    def counting(block, idx, layout):
        calls.append((block.blockNumber(), idx))
        return orig(block, idx, layout)
    w._section_span = counting
    cached = w._reading_geometry()
    assert len(calls) == 2                          # OPENER und FIGURE

    def uncached(block, idx, layout):
        return orig(block, idx, layout)[:3] + (None, None)
    w._section_span = uncached
    w._geom_cache = None
    assert w._reading_geometry() == cached


@pytest.mark.parametrize("first_line, second_line", [(4, 2), (2, 4), (5, 3), (3, 5)])
def test_abschnittsende_haengt_nicht_von_der_ankerzeile_ab(song, qapp,
                                                           first_line, second_line):
    """Anker auf einer Leerzeile hinter der letzten Textzeile: Der Abschnitt
    endet trotzdem an deren Unterkante, egal welcher Anker zuerst kommt
    (Review zu #100)."""
    w, pos, box = song
    w._browser.setPlainText("\n".join(
        ["Titel", "OPENER", "Circle left", "Last line", "", "",
         "FIGURE", "Heads square thru"]))
    qapp.processEvents()
    w._active_anchors = lambda: [(8.0, pos(first_line)), (20.0, pos(second_line)),
                                 (40.0, pos(7))]
    end = pytest.approx(box(3)[1])                  # Ende von "Last line"
    assert w._reading_geometry()["end_ys"][:2] == [end, end]


# ---------------------------------------------------------------------------
# intern#148: In-Lesebalken Countdown
# ---------------------------------------------------------------------------

def _countdown_song(song):
    w, pos, _box = song
    w._active_anchors = lambda: [(8.0, pos(1)), (36.0, pos(4)), (37.0, pos(5)),
                                 (60.0, pos(8)), (90.0, pos(6)), (120.0, pos(8))]
    return w


def test_abschnittswechsel_aus_ueberschrift_und_ruecksprung(song):
    w = _countdown_song(song)
    assert w._reading_geometry()["changes"] == [37.0, 90.0]


def test_countdown_zaehlt_die_beats_bis_zum_wechsel(song):
    w = _countdown_song(song)
    w.update_scroll(30.0, DUR, 120.0)               # 14 Beats entfernt
    assert w._band_countdown is None
    w.update_scroll(33.1, DUR, 120.0)
    assert w._band_countdown == 8
    w.update_scroll(36.9, DUR, 120.0)
    assert w._band_countdown == 1
    assert not w._reading_band.grab().isNull()      # Malen mit Zahl laeuft durch


def test_countdown_abschaltbar_und_vorlauf_einstellbar(song, ini):
    w = _countdown_song(song)
    ini.setValue("lyrics/reading_band_countdown_beats", "4")
    w.reload_reading_settings()
    w.update_scroll(33.1, DUR, 120.0)
    assert w._band_countdown is None
    w.update_scroll(35.6, DUR, 120.0)
    assert w._band_countdown == 3
    ini.setValue("lyrics/reading_band_countdown", "false")
    w.reload_reading_settings()
    w.update_scroll(35.6, DUR, 120.0)
    assert w._band_countdown is None


def test_ohne_bpm_kein_countdown(song):
    w = _countdown_song(song)
    w.update_scroll(36.0, DUR)
    assert w._band_countdown is None


# ---------------------------------------------------------------------------
# intern#295: Der Textsprung schiebt den Lesebalken nicht oben aus dem Fenster.
# Der vorgezogene Scroll geht nur so weit, dass der Balken eine Textzeile unter
# der Oberkante bleibt (ohne Balken: die gesungene Zeile).
# ---------------------------------------------------------------------------

def _line_px(w):
    return QFontMetricsF(w._browser.font()).lineSpacing()


def _tall(w, qapp):
    """Fenster in ueblicher Hoehe: Im 300-px-Fenster des Fixtures ist schon ohne
    langen Sprung kaum Platz ueber der Leseposition."""
    w.resize(400, 800)
    qapp.processEvents()
    return w


def _long_jump(w):
    """Zwischen 60 s und 64 s springt der Text 110 Zeilen weiter; mit -4 s
    Textsprung steht der Scroll bei 62 s schon dort, der Balken noch mitten
    im alten Rest."""
    doc = w._browser.document()

    def p(n):
        return doc.findBlockByNumber(n).position()
    w._active_anchors = lambda: [(20.0, p(10)), (60.0, p(40)), (64.0, p(150))]
    w._text_jump_offset = -4
    return w


@pytest.mark.parametrize("tall", [False, True])
def test_textsprung_haelt_den_lesebalken_im_fenster(widget, qapp, tall):
    w = _long_jump(_tall(widget, qapp) if tall else widget)
    w.update_scroll(62.0, DUR, 120.0)
    rect = w._reading_band.band_rect()
    assert rect.top() >= _line_px(w) - 1


def test_mit_dem_abschnittswechsel_scrollt_es_wieder_wie_bisher(widget, qapp):
    w = _long_jump(_tall(widget, qapp))
    w.update_scroll(62.0, DUR)
    w.update_scroll(64.0, DUR)
    bar = w._browser.verticalScrollBar()
    assert bar.value() == w._sync_scroll_target(64.0, DUR, bar.maximum())


def test_ohne_lesebalken_bleibt_die_gesungene_zeile_im_fenster(widget):
    w = _long_jump(widget)
    w._reading_band_enabled = False
    w.update_scroll(62.0, DUR)
    sung = w._sung_doc_y(62.0, DUR, w._reading_geometry())
    on_screen = sung - w._browser.verticalScrollBar().value()
    assert on_screen >= 1.5 * _line_px(w) - 1      # halbe Zeile + eine Zeile Abstand


def test_wo_der_rest_passt_scrollt_es_unveraendert(widget, qapp):
    _with_anchor(_tall(widget, qapp))
    widget._text_jump_offset = -4
    widget.update_scroll(ANCHOR_SEC, DUR)
    bar = widget._browser.verticalScrollBar()
    assert bar.value() == widget._sync_scroll_target(ANCHOR_SEC, DUR, bar.maximum())


def test_im_syncpoint_modus_keine_begrenzung(widget, ini):
    y_anchor = _with_anchor(widget)
    ini.setValue("lyrics/reading_position_pct", "0")
    widget.reload_reading_settings()
    widget._sync_mode = True
    widget.update_scroll(ANCHOR_SEC, DUR)
    assert widget._browser.verticalScrollBar().value() == int(y_anchor)


def test_vor_dem_ruecksprung_bleibt_der_balken_unten_im_fenster(widget):
    """intern#297: Mit Textsprung erreicht der Scroll das Abschnittsende 4 s vor
    dem Balken. Er darf nicht schon zurueckspringen, solange der Balken unten
    noch die letzten Zeilen markiert."""
    doc = widget._browser.document()
    a = doc.findBlockByNumber(60).position()
    b = doc.findBlockByNumber(140).position()
    # 2 Zeilen/s; das Abschnittsende (letzte Zeile) erreicht er gegen 90 s
    widget._active_anchors = lambda: [(20.0, a), (60.0, b), (100.0, a)]
    widget._text_jump_offset = -4
    vp_h = widget._browser.viewport().height()
    t = 80.0
    while t < 100.0:
        widget.update_scroll(t, DUR)
        rect = widget._reading_band.band_rect()
        assert rect.bottom() <= vp_h, t
        t += 0.05


def test_beim_ruecksprung_bleibt_der_balken_im_fenster(widget):
    """Wiederholung mit Textsprung: Der Scroll ist schon am Figur-Anfang und
    weiter, der Balken gleitet erst danach zurueck. Der Zitterschutz darf das
    Mitziehen dabei nicht bremsen (hoechstens wenige Pixel)."""
    doc = widget._browser.document()
    a = doc.findBlockByNumber(60).position()
    b = doc.findBlockByNumber(140).position()
    widget._active_anchors = lambda: [(20.0, a), (60.0, b), (61.0, a), (100.0, b)]
    widget._text_jump_offset = -4
    line = _line_px(widget)
    t = 50.0
    while t < 70.0:
        widget.update_scroll(t, DUR)
        assert widget._reading_band.band_rect().top() >= line - 5, t
        t += 0.05


# ---------------------------------------------------------------------------
# intern#298: "Lesebalken timen" verschiebt den Balken zeitlich (negativ =
# frueher). Der Countdown zaehlt weiter bis zum echten Wechsel, die Begrenzung
# aus intern#295/#297 schuetzt den verschobenen Balken.
# ---------------------------------------------------------------------------

def test_lesebalken_timen_standard_null_aendert_nichts(widget):
    y_anchor = _with_anchor(widget)
    assert widget._reading_band_offset == 0
    widget.update_scroll(ANCHOR_SEC, DUR)
    assert widget._band_doc_y == y_anchor


def test_negativer_versatz_laesst_den_balken_frueher_laufen(widget):
    _long_jump(widget)
    widget._text_jump_offset = 0
    geom = widget._reading_geometry()
    widget._reading_band_offset = -4
    widget.update_scroll(30.0, DUR)
    assert widget._band_doc_y == int(widget._sung_doc_y(34.0, DUR, geom))


def test_mit_gleichem_wert_wie_textsprung_steht_der_balken_auf_der_leseposition(
        widget, qapp):
    y_anchor = _with_anchor(_tall(widget, qapp))
    widget._text_jump_offset = -4
    widget._reading_band_offset = -4
    widget.update_scroll(ANCHOR_SEC - 4, DUR)
    assert widget._band_doc_y == y_anchor
    assert abs(_band_center_on_screen(widget) - widget._read_offset()) <= 2


def test_versatz_ohne_syncpoints_proportional(widget):
    widget._active_anchors = lambda: []
    widget._reading_band_offset = -4
    widget.update_scroll(DUR / 2, DUR)
    doc_h = widget._browser.document().size().height()
    assert widget._band_doc_y == int((DUR / 2 + 4) / DUR * doc_h)
    # Der Scroll bleibt beim gesungenen Text auf der Leseposition
    bar = widget._browser.verticalScrollBar()
    assert bar.value() == int(doc_h / 2 - widget._read_offset())


def test_countdown_zaehlt_mit_versatz_bis_zum_echten_wechsel(song):
    w = _countdown_song(song)
    w._reading_band_offset = -4
    w.update_scroll(33.1, DUR, 120.0)
    assert w._band_countdown == 8
    w.update_scroll(36.9, DUR, 120.0)
    assert w._band_countdown == 1


@pytest.mark.parametrize("offset", [-10, 10])
def test_verschobener_balken_bleibt_im_fenster(widget, offset):
    w = _long_jump(widget)
    w._text_jump_offset = 0
    w._reading_band_offset = offset
    vp_h = w._browser.viewport().height()
    line = _line_px(w)
    t = 40.0
    while t < 80.0:
        w.update_scroll(t, DUR)
        rect = w._reading_band.band_rect()
        assert rect.top() >= line - 5, t
        assert rect.bottom() <= vp_h, t
        t += 0.25


def test_im_syncpoint_modus_kein_versatz(widget):
    y_anchor = _with_anchor(widget)
    widget._reading_band_offset = -4
    widget._sync_mode = True
    assert widget._band_doc_y_at(ANCHOR_SEC, DUR, widget._reading_geometry()) == y_anchor
