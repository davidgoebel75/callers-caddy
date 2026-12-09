"""Sequenz loeschen im Sequenz-Detail (intern#275).

Nach dem Loeschen zeigt das Detail die naechste Sequenz oder ist leer. Den Wechsel
muss es melden, sonst tanzt Square Flow weiter die geloeschte Sequenz und das
Lyric-Feld bleibt stehen. Ohne Sequenz ist auch "Taminations" gesperrt.
"""
from types import SimpleNamespace

import pytest

from sequences_widget import SequenceViewWidget
from caddy.choreo.square_flow_widget import SquareFlowWidget


class _Settings:
    def __init__(self, **vals):
        self.vals = {f"square_flow/{k}": v for k, v in vals.items()}

    def value(self, key, default=None, type=None):
        return self.vals.get(key, default)


@pytest.fixture
def db(tmp_path, keep):
    from song_db import SongDatabase

    return keep(SongDatabase(str(tmp_path / "test.db")))


def _verdrahtet(db, keep):
    """Sequenz-Detail und Square Flow wie main._push_sequence_to_square_flow."""
    view = keep(SequenceViewWidget(db=db))
    flow = keep(SquareFlowWidget(settings=_Settings(enabled=True)))
    jobs = []

    class _Worker:
        def request(self, *args, **kw):
            jobs.append((args, kw))

    flow._worker = _Worker()
    meldungen = []

    def gewechselt():
        meldungen.append(view.current_sequence_id())
        flow.set_sequence(view.current_calls(), view.current_sequence_type(),
                          seq_id=view.current_sequence_id())

    view.on_current_sequence_changed = gewechselt
    return view, flow, jobs, meldungen


def test_loeschen_meldet_die_naechste_sequenz(db, keep):
    a = db.insert_sequence(["Heads Square Thru 4", "Allemande Left"], seq_type="Hoedown")
    b = db.insert_sequence(["Sides Square Thru 4", "Right And Left Grand"],
                           seq_type="Hoedown")
    view, flow, jobs, meldungen = _verdrahtet(db, keep)
    view.set_sequence(db, [a, b], 0)
    assert flow._seq[0] == ("Heads Square Thru 4", "Allemande Left")
    meldungen.clear()

    db.delete_sequences([a])
    view.remove_id_after_delete(a)
    assert meldungen == [b]                                   # Wechsel gemeldet
    assert flow._seq[0] == ("Sides Square Thru 4", "Right And Left Grand")
    assert jobs[-1][1]["seq_id"] == b                         # Square Flow rechnet b


def test_letzte_geloescht_square_flow_zeigt_keine_sequenz(db, keep):
    a = db.insert_sequence(["Heads Square Thru 4", "Allemande Left"], seq_type="Hoedown")
    view, flow, jobs, meldungen = _verdrahtet(db, keep)
    view.set_sequence(db, [a], 0)
    assert flow._seq is not None
    n_jobs = len(jobs)
    meldungen.clear()

    db.delete_sequences([a])
    view.remove_id_after_delete(a)
    assert meldungen == [None]                                # Wechsel auf "leer" gemeldet
    assert flow._seq is None                                  # keine Sequenz mehr
    assert len(jobs) == n_jobs                                # kein neuer Lauf


def test_taminations_ohne_sequenz_gesperrt(db, keep):
    a = db.insert_sequence(["Heads Square Thru 4", "Allemande Left"])
    w = keep(SequenceViewWidget(db=db))
    w.set_sequence(db, [a], 0)
    w.set_taminations_enabled(True, online=True)
    assert w._btn_tam.isEnabled()

    w.set_sequence(db, [], 0)                                 # Filter ohne Treffer
    assert not w._btn_tam.isEnabled()
    w.set_taminations_enabled(True, online=True)              # z. B. Online-Wechsel
    assert not w._btn_tam.isEnabled()

    w.set_sequence(db, [a], 0)                                # wieder mit Treffer
    assert w._btn_tam.isEnabled()
    w.remove_id_after_delete(a)                               # letzte geloescht
    assert not w._btn_tam.isEnabled()


def test_taminations_offline_bleibt_gesperrt(db, keep):
    a = db.insert_sequence(["Heads Square Thru 4"])
    w = keep(SequenceViewWidget(db=db))
    w.set_taminations_enabled(True, online=False)
    w.set_sequence(db, [a], 0)                                # Liste da, aber offline
    assert not w._btn_tam.isEnabled()


def test_restore_shown_schaltet_die_knoepfe_wieder_ein(db, keep):
    a = db.insert_sequence(["Heads Square Thru 4", "Allemande Left"])
    w = keep(SequenceViewWidget(db=db))
    w.set_taminations_enabled(True, online=True)
    w.set_sequence(db, [a], 0)
    gemerkt = w.shown_state()
    w.set_sequence(db, [], 0)                                 # zwischendurch leer
    w.restore_shown(gemerkt)
    for btn in (w._btn_delete, w._btn_edit, w._btn_to_notes, w._btn_tam):
        assert btn.isEnabled()


# --- Verdrahtung in main.py ---------------------------------------------------

def _fenster(db, view, liste=()):
    """Nur die Teile von P29MainWindow, die beim Loeschen beteiligt sind.
    liste: was die Sequenzliste nach dem Loeschen zeigt."""
    import main

    lyrics, flow = [], []
    win = SimpleNamespace(
        db=db, sequence_view_widget=view,
        sequences_widget=SimpleNamespace(_populate_dropdowns=lambda: None,
                                         load_sequences=lambda: None,
                                         get_filtered_seq_ids=lambda: list(liste)),
        lyrics_widget=SimpleNamespace(
            refresh_dynamic_from_sequence=lambda: lyrics.append(view.current_sequence_id())),
        square_flow_widget=SimpleNamespace())
    win._push_sequence_to_square_flow = lambda: flow.append(view.current_sequence_id())
    view.on_current_sequence_changed = \
        lambda: main.P29MainWindow._on_detail_sequence_changed(win)
    return win, lyrics, flow


def _drei(db):
    return [db.insert_sequence([call, "Allemande Left"], seq_type="Hoedown")
            for call in ("Heads Square Thru 4", "Sides Square Thru 4", "Heads Lead Right")]


def test_loeschen_im_detail_lyric_feld_und_square_flow_folgen(db, keep):
    import main

    a, b, _c = _drei(db)
    view = keep(SequenceViewWidget(db=db))
    view.set_sequence(db, [a, b], 0)
    win, lyrics, flow = _fenster(db, view)
    main.P29MainWindow._on_sequence_view_delete(win, a)
    assert lyrics == [b] and flow == [b]


def test_loeschen_in_der_liste_meldet_den_wechsel(db, keep):
    import main

    a, b, c = _drei(db)
    view = keep(SequenceViewWidget(db=db))
    view.set_sequence(db, [a, b, c], 0)
    win, lyrics, flow = _fenster(db, view)
    db.delete_sequences([a, b])
    main.P29MainWindow._on_sequences_deleted(win, [a, b])
    # Genau eine Meldung: einzeln je ID geloescht, sprang das Detail erst auf b
    # (Testluecke aus dem Review zu #213)
    assert lyrics == [c] and flow == [c]


def test_main_verdrahtet_loeschen_und_wechsel(quelltext):
    """Ohne diese Zeilen erreicht das Loeschen weder Detail noch Square Flow."""
    import main

    src = quelltext(main.P29MainWindow)
    for zeile in ("self.sequence_view_widget.on_current_sequence_changed = "
                  "self._on_detail_sequence_changed",
                  "self.sequence_view_widget.on_delete_sequence = self._on_sequence_view_delete",
                  "self.sequences_widget.on_sequences_deleted = self._on_sequences_deleted"):
        assert quelltext.code(zeile) in src, zeile


# --- intern#289: Nacharbeiten aus dem Review zu #206 --------------------------

def test_zufall_aus_leerem_detail_schaltet_die_knoepfe_ein(db, keep):
    """sync_pool fuellt ein leeres Detail (Regel "Zufaellige Sequenz"); nach dem
    Sprung muessen Loeschen, Bearbeiten, +Notiz und Taminations frei sein."""
    a, b, _c = _drei(db)
    w = keep(SequenceViewWidget(db=db))
    w.set_taminations_enabled(True, online=True)
    w.set_sequence(db, [], 0)                                 # Filter ohne Treffer
    w.sync_pool([a, b])
    w._go_random()
    assert w.current_sequence_id() in (a, b)
    for btn in (w._btn_delete, w._btn_edit, w._btn_to_notes, w._btn_tam):
        assert btn.isEnabled()


def test_taminations_ohne_square_flow_gesperrt(db, keep):
    """_tam_allowed: ohne Square Flow bleibt "Taminations" gesperrt, auch online."""
    a = db.insert_sequence(["Heads Square Thru 4"])
    w = keep(SequenceViewWidget(db=db))
    w.set_taminations_enabled(False, online=True)
    w.set_sequence(db, [a], 0)
    assert not w._btn_tam.isEnabled()
    assert w._btn_delete.isEnabled()                          # die anderen schon


def _lyric_feld(tmp_path, view):
    """Echtes Lyric-Feld mit Dynamic Lyrics, verbunden wie in main.py."""
    from PySide6.QtCore import QSettings
    from lyrics_widget import LyricsWidget
    from path_manager import PathManager

    ini = QSettings(str(tmp_path / "t.ini"), QSettings.IniFormat)
    lw = LyricsWidget(PathManager(ini))
    lw._settings = ini
    lw._browser.setHtml("<p>OPENER</p><p>FIGURE</p><p>alt 1</p><p>alt 2</p><p>CLOSER</p>")
    lw._lyrics_loaded = True
    lw._rebuild_line_offsets()
    lw._cache_original_sizes()
    lw._lyric_sections = {n: (1, 3) for n in ("figure1", "figure2", "figure3", "figure4")}
    lw._sync_anchors = []
    lw.get_current_sequence_calls = view.current_calls
    lw._dynamic_enabled = True
    lw._apply_dynamic()
    return lw


def test_loeschen_im_detail_lyric_feld_zeigt_die_naechste(db, keep, qapp, tmp_path):
    """Review #206: Das Lyric-Feld nicht nur bis zum Aufruf pruefen, sondern bis
    zum gezeigten Text (refresh_dynamic_from_sequence rendert verzoegert)."""
    import main

    a, b, _c = _drei(db)
    view = keep(SequenceViewWidget(db=db))
    view.set_sequence(db, [a, b], 0)
    win, _lyrics, _flow = _fenster(db, view)
    lw = keep(_lyric_feld(tmp_path, view))
    win.lyrics_widget = lw
    assert lw._browser.document().findBlockByNumber(2).text() == "Heads Square Thru 4"

    db.delete_sequences([a])
    main.P29MainWindow._on_sequence_view_delete(win, a)
    qapp.processEvents()                                      # verzoegerter Re-Render
    assert lw._browser.document().findBlockByNumber(2).text() == "Sides Square Thru 4"


def test_loeschen_in_der_liste_ohne_die_gezeigte_kein_wechsel(db, keep):
    """intern#281: Die gezeigte bleibt, Lyric-Feld und Square Flow bleiben still."""
    import main

    a, b, c = _drei(db)
    view = keep(SequenceViewWidget(db=db))
    view.set_sequence(db, [a, b, c], 2)
    win, lyrics, flow = _fenster(db, view)
    db.delete_sequences([a, b])
    main.P29MainWindow._on_sequences_deleted(win, [a, b])
    assert view.current_sequence_id() == c
    assert lyrics == [] and flow == []



# --- intern#288: Duplikate-Dialog meldet das Loeschen ---------------------------

def test_duplikate_entfernen_liefert_die_geloeschten_ids(db):
    a = db.insert_sequence(["Heads Square Thru 4", "Allemande Left"])
    b = db.insert_sequence(["Heads Square Thru 4", "Allemande Left"])
    c = db.insert_sequence(["Sides Square Thru 4", "Allemande Left"])
    d = db.insert_sequence(["Sides Square Thru 4", "Allemande Left"])
    assert sorted(db.remove_duplicate_sequences()) == [b, d]
    assert db.remove_duplicate_sequences() == []
    assert a and c


def test_duplikate_dialog_meldet_dem_detail_das_loeschen(db, keep, monkeypatch):
    """Review #213 (ohne Muss): Entfernt der Duplikate-Dialog die gezeigte Sequenz,
    muss das Detail weiterspringen, sonst zeigt es eine nicht mehr vorhandene."""
    import main

    a, b, c = _drei(db)
    dup = db.insert_sequence(["Heads Square Thru 4", "Allemande Left"], seq_type="Hoedown")
    view = keep(SequenceViewWidget(db=db))
    view.set_sequence(db, [a, b, c, dup], 3)                  # gezeigt: das Duplikat
    win, lyrics, flow = _fenster(db, view)
    win._on_sequences_deleted = lambda ids: main.P29MainWindow._on_sequences_deleted(win, ids)

    class _Dialog:
        def __init__(self, db_, parent=None):
            self._ids = []

        def exec(self):
            self._ids = db.remove_duplicate_sequences()

        def deleteLater(self):               # intern#304: owned_dialog raeumt ab
            pass

        def deleted_count(self):
            return len(self._ids)

        def deleted_ids(self):
            return list(self._ids)

    monkeypatch.setattr(main, "DeduplicationDialog", _Dialog)
    main.P29MainWindow._on_deduplication(win)
    assert view.current_sequence_id() == c                    # die vorige verbliebene
    assert lyrics == [c] and flow == [c]


# --- Review #213: letzte Sequenz eines Typs geloescht ---------------------------

def _typ_geloescht(db):
    a, b, _c = _drei(db)
    singer = db.insert_sequence(["Heads Promenade Half", "Allemande Left"],
                                seq_type="Singer")
    return a, b, singer


def test_letzte_des_typs_geloescht_detail_zeigt_die_liste(db, keep):
    """Typfilter faellt auf "Alle" zurueck: das Detail zeigt die Liste ab der
    ersten Sequenz statt leer zu bleiben, mit genau einer Meldung."""
    a, b, singer = _typ_geloescht(db)
    view = keep(SequenceViewWidget(db=db))
    view.set_sequence(db, [singer], 0)                        # Filter "Singer"
    meldungen = []
    view.on_current_sequence_changed = (
        lambda: meldungen.append(view.current_sequence_id()))
    db.delete_sequences([singer])
    view.remove_ids_after_delete([singer], [a, b])            # Liste jetzt "Alle"
    assert view.current_sequence_id() == a
    assert view._lbl_pos.text() == "1 / 2"
    assert view._btn_delete.isEnabled()
    assert meldungen == [a]


def test_letzte_des_typs_im_detail_geloescht_ueber_main(db, keep):
    import main

    a, b, singer = _typ_geloescht(db)
    view = keep(SequenceViewWidget(db=db))
    view.set_sequence(db, [singer], 0)
    win, lyrics, flow = _fenster(db, view, liste=[a, b])
    db.delete_sequences([singer])
    main.P29MainWindow._on_sequence_view_delete(win, singer)
    assert view.current_sequence_id() == a
    assert lyrics == [a] and flow == [a]


def test_letzte_des_typs_in_der_liste_geloescht_ueber_main(db, keep):
    import main

    a, b, singer = _typ_geloescht(db)
    view = keep(SequenceViewWidget(db=db))
    view.set_sequence(db, [singer], 0)
    win, lyrics, flow = _fenster(db, view, liste=[a, b])
    db.delete_sequences([singer])
    main.P29MainWindow._on_sequences_deleted(win, [singer])
    assert view.current_sequence_id() == a
    assert lyrics == [a] and flow == [a]


def test_alles_geloescht_bleibt_leer(db, keep):
    """Ohne Treffer in der Liste bleibt es beim leeren Detail."""
    import main

    a, _b, _c = _drei(db)
    view = keep(SequenceViewWidget(db=db))
    view.set_sequence(db, [a], 0)
    win, lyrics, flow = _fenster(db, view, liste=[])
    db.delete_sequences([a])
    main.P29MainWindow._on_sequences_deleted(win, [a])
    assert view.current_sequence_id() is None
    assert lyrics == [None] and flow == [None]


# --- Review zu #215 -------------------------------------------------------------

def test_liste_wird_nur_im_leer_fall_gelesen(db, keep):
    """get_filtered_seq_ids kostet auf grossen DBs rund 20 ms im Hauptthread:
    main uebergibt es als Callable, das Detail ruft es nur, wenn es leer wird."""
    import main

    a, b, singer = _typ_geloescht(db)
    view = keep(SequenceViewWidget(db=db))
    view.set_sequence(db, [a, b], 0)
    win, _lyrics, _flow = _fenster(db, view, liste=[b, singer])
    reads = []
    win.sequences_widget.get_filtered_seq_ids = lambda: reads.append(1) or [b, singer]
    db.delete_sequences([a])
    main.P29MainWindow._on_sequence_view_delete(win, a)
    main.P29MainWindow._on_sequences_deleted(win, [a])        # nicht mehr gezeigt
    assert reads == []
    db.delete_sequences([b])
    main.P29MainWindow._on_sequences_deleted(win, [b])        # Detail wird leer
    assert reads == [1]
    assert view.current_sequence_id() == singer


def _dedup_fenster(db, view, monkeypatch, liste):
    """_on_deduplication mit dem echten Duplikate-Dialog; protokolliert die
    Reihenfolge von Dropdowns und Liste."""
    import main
    import dialogs_location_program as dlp

    win, lyrics, flow = _fenster(db, view, liste=liste)
    order = []
    win.sequences_widget._populate_dropdowns = lambda: order.append("dropdowns")
    win.sequences_widget.load_sequences = lambda: order.append("liste")
    win._on_sequences_deleted = lambda ids: main.P29MainWindow._on_sequences_deleted(win, ids)
    monkeypatch.setattr(dlp.QMessageBox, "warning", lambda *a, **k: dlp.QMessageBox.Ok)
    monkeypatch.setattr(dlp.QMessageBox, "information", lambda *a, **k: None)
    # Das Fenster ist ein Stellvertreter, als Qt-Elternteil taugt es nicht
    monkeypatch.setattr(main, "DeduplicationDialog",
                        lambda db_, parent=None: dlp.DeduplicationDialog(db_))
    return win, lyrics, flow, order


def test_echter_duplikate_dialog_sammelt_ueber_mehrere_durchgaenge(db, keep, monkeypatch):
    """deleted_ids() des echten DeduplicationDialog: zwei Bereinigungen in einem
    Dialog, beide Ergebnisse kommen beim Detail an."""
    import main
    import dialogs_location_program as dlp

    a, b, c = _drei(db)
    dup_a = db.insert_sequence(["Heads Square Thru 4", "Allemande Left"], seq_type="Hoedown")
    view = keep(SequenceViewWidget(db=db))
    view.set_sequence(db, [a, b, c, dup_a], 3)
    win, lyrics, flow, order = _dedup_fenster(db, view, monkeypatch, liste=[a, b, c])
    seen = {}

    def exec_(dlg):
        dlg._on_clean()                                       # erster Durchgang
        seen["dup_c"] = db.insert_sequence(["Heads Lead Right", "Allemande Left"],
                                           seq_type="Hoedown")
        dlg._refresh_stats()
        dlg._on_clean()                                       # zweiter Durchgang
        seen["ids"] = dlg.deleted_ids()
        return 1

    monkeypatch.setattr(dlp.DeduplicationDialog, "exec", exec_)
    main.P29MainWindow._on_deduplication(win)
    assert sorted(seen["ids"]) == sorted([dup_a, seen["dup_c"]])
    assert view.current_sequence_id() == c
    assert lyrics == [c] and flow == [c]
    assert order == ["dropdowns", "liste"]


def test_duplikat_war_letztes_seines_typs_detail_zeigt_die_liste(db, keep, monkeypatch):
    """Duplikate zaehlen nur nach calls_json, der Typ darf abweichen. War das
    entfernte das letzte seines gefilterten Typs, muessen die Dropdowns vor der
    Liste neu gefuellt werden (Typfilter -> "Alle"), dann greift der Rueckfall."""
    import main
    import dialogs_location_program as dlp

    a, b, _c = _drei(db)
    singer_dup = db.insert_sequence(["Heads Square Thru 4", "Allemande Left"],
                                    seq_type="Singer")
    view = keep(SequenceViewWidget(db=db))
    view.set_sequence(db, [singer_dup], 0)                    # Filter "Singer"
    win, lyrics, flow, order = _dedup_fenster(db, view, monkeypatch, liste=[a, b])
    monkeypatch.setattr(dlp.DeduplicationDialog, "exec",
                        lambda dlg: dlg._on_clean() or 1)
    main.P29MainWindow._on_deduplication(win)
    assert order == ["dropdowns", "liste"]
    assert view.current_sequence_id() == a
    assert lyrics == [a] and flow == [a]
