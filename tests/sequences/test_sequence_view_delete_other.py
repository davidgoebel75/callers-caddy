"""Sequenz loeschen, die nicht gezeigt wird (intern#281).

Wird eine andere als die gezeigte Sequenz geloescht, bleibt das Sequenz-Detail
stehen: nur Index und Positionsanzeige ruecken nach, kein Sequenzwechsel. Werden
mehrere auf einmal geloescht, springt das Detail hoechstens einmal.
"""
import pytest

from sequences_widget import SequenceViewWidget


@pytest.fixture
def db(tmp_path, keep):
    from song_db import SongDatabase

    return keep(SongDatabase(str(tmp_path / "test.db")))


def _view(db, keep, n, gezeigt):
    ids = [db.insert_sequence([f"Heads Square Thru {i}", "Allemande Left"])
           for i in range(1, n + 1)]
    view = keep(SequenceViewWidget(db=db))
    view.set_sequence(db, list(ids), gezeigt)
    meldungen = []
    view.on_current_sequence_changed = \
        lambda: meldungen.append(view.current_sequence_id())
    return view, ids, meldungen


def _loeschen(db, view, ids):
    db.delete_sequences(ids)
    view.remove_ids_after_delete(ids)


def test_davor_geloescht_gezeigte_bleibt(db, keep):
    view, ids, meldungen = _view(db, keep, 4, 3)        # gezeigt: vierte
    _loeschen(db, view, [ids[0]])                        # erste geloescht
    assert view.current_sequence_id() == ids[3]
    assert view._lbl_pos.text() == "3 / 3"
    assert not view._btn_next.isEnabled() and view._btn_prev.isEnabled()
    assert meldungen == []


def test_dahinter_geloescht_gezeigte_bleibt(db, keep):
    view, ids, meldungen = _view(db, keep, 4, 1)        # gezeigt: zweite
    _loeschen(db, view, [ids[3]])
    assert view.current_sequence_id() == ids[1]
    assert view._lbl_pos.text() == "2 / 3"
    assert meldungen == []


def test_einzeln_ueber_alten_namen(db, keep):
    view, ids, meldungen = _view(db, keep, 4, 3)
    db.delete_sequences([ids[0]])
    view.remove_id_after_delete(ids[0])                  # Weg aus dem Detail
    assert view.current_sequence_id() == ids[3]
    assert meldungen == []


def test_mehrere_ohne_die_gezeigte(db, keep):
    view, ids, meldungen = _view(db, keep, 5, 2)        # gezeigt: dritte
    _loeschen(db, view, [ids[0], ids[4], ids[1]])
    assert view.current_sequence_id() == ids[2]
    assert view._lbl_pos.text() == "1 / 2"
    assert meldungen == []


def test_gezeigte_geloescht_wie_bisher_die_naechste(db, keep):
    view, ids, meldungen = _view(db, keep, 4, 1)
    _loeschen(db, view, [ids[1]])
    assert view.current_sequence_id() == ids[2]
    assert view._lbl_pos.text() == "2 / 3"
    assert meldungen == [ids[2]]


def test_gezeigte_am_ende_geloescht_die_vorige(db, keep):
    view, ids, meldungen = _view(db, keep, 3, 2)
    _loeschen(db, view, [ids[2]])
    assert view.current_sequence_id() == ids[1]
    assert meldungen == [ids[1]]


def test_mehrere_mit_der_gezeigten_ein_wechsel(db, keep):
    view, ids, meldungen = _view(db, keep, 5, 1)        # gezeigt: zweite
    _loeschen(db, view, [ids[1], ids[2], ids[0]])        # samt Nachbarn
    assert view.current_sequence_id() == ids[3]          # naechste verbliebene
    assert view._lbl_pos.text() == "1 / 2"
    assert meldungen == [ids[3]]                         # genau eine Meldung


def test_alle_geloescht_leer(db, keep):
    view, ids, meldungen = _view(db, keep, 3, 1)
    _loeschen(db, view, list(ids))
    assert view.current_sequence_id() is None
    assert meldungen == [None]


def test_unbekannte_ids_aendern_nichts(db, keep):
    view, ids, meldungen = _view(db, keep, 3, 1)
    view.remove_ids_after_delete([999999])
    assert view.current_sequence_id() == ids[1]
    assert view._lbl_pos.text() == "2 / 3"
    assert meldungen == []


def test_gezeigte_bleibt_mit_takten_und_hinterlegter_zeile(db, keep):
    """Testluecke aus dem Review zu #213: Bleibt die gezeigte stehen, darf das
    Detail nicht neu aufbauen (_update_content), sonst gehen die Takte von Square
    Flow und die hinterlegte Zeile verloren."""
    view, ids, _ = _view(db, keep, 3, 1)
    info = {"beats": [4, 4], "total": 8, "singer": False, "fail_card": None,
            "warn": False, "warn_text": ""}
    view.set_flow_info(view.current_calls(), info)
    view.set_flow_line(1)
    _loeschen(db, view, [ids[0]])
    assert view.current_sequence_id() == ids[1]
    assert view._flow == info
    assert view._flow_line == 1
