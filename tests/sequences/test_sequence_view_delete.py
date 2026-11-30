"""Sequenz loeschen im Sequenz-Detail (intern#275).

Nach dem Loeschen zeigt das Detail die naechste Sequenz oder ist leer. Den Wechsel
muss es melden, sonst tanzt Square Flow weiter die geloeschte Sequenz und das
Lyric-Feld bleibt stehen. Ohne Sequenz ist auch "Taminations" gesperrt.
"""
import inspect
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

def _fenster(db, view):
    """Nur die Teile von P29MainWindow, die beim Loeschen beteiligt sind."""
    import main

    lyrics, flow = [], []
    win = SimpleNamespace(
        db=db, sequence_view_widget=view,
        sequences_widget=SimpleNamespace(_populate_dropdowns=lambda: None,
                                         load_sequences=lambda: None),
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
    assert lyrics[-1] == c and flow[-1] == c


def test_main_verdrahtet_loeschen_und_wechsel():
    """Ohne diese Zeilen erreicht das Loeschen weder Detail noch Square Flow."""
    import main

    source = inspect.getsource(main.P29MainWindow)
    flach = " ".join(source.replace(chr(92), " ").split())   # ohne Zeilenfortsetzungen
    for zeile in ("self.sequence_view_widget.on_current_sequence_changed = "
                  "self._on_detail_sequence_changed",
                  "self.sequence_view_widget.on_delete_sequence = self._on_sequence_view_delete",
                  "self.sequences_widget.on_sequences_deleted = self._on_sequences_deleted"):
        assert zeile in flach, zeile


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
