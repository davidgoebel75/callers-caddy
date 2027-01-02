"""Heilung beim Start: feste Zuordnungen Call-Text -> Figuren (intern#129).

Bestands-DBs tragen Zuordnungen auf Figuren-IDs, die es seit dem MS50-Umbau
nicht mehr gibt, und falsche auf aehnlich klingende Figuren. Der erste Start mit
der neuen Version stellt sie richtig, ohne Zutun des Callers. Was der Caller
anders zugeordnet hat, bleibt.
"""
import json
import os
from types import SimpleNamespace

import pytest

import song_db
from caddy.sequences import call_text_corrections as liste
from song_db import SongDatabase

FACE = "call_face"
FILLER = "filler_words"
CENTERS_IN = "call_centers_in"
REACH_OUT = "call_reach_out"
SWAP_TOP = "call_reverse_swap_the_top"
CENTRAL = "concept_central"
CLOVER = "concept_clover_and_anything"

# Call-Text: bisherige Figuren in der Bestands-DB
VORHER = {
    "Face In": ["action_face_in"],                    # verwaist
    "Heads Right & Left Thru & Backaway": ["action_back_away"],   # verwaist -> Menge
    "Stretch Reverse The Pass": ["call_reverse_the_pass"],   # ID gilt ab v5 wieder
    "Flip The Top": ["call_flip_the_top"],            # verwaist, ohne Figur
    "Unbekannter Text": ["action_weg"],               # verwaist, nicht gelistet
    "Face Left": [FILLER],
    "Ends Face In": [CENTERS_IN],                     # gelistete falsche Figur
    "Ends Face Out": [CENTERS_IN],                    # eigene Wahl (gelistet: Reach Out)
    "Centers Face In": [CENTERS_IN, REACH_OUT],       # eigene Menge
    "Clover And Central Scramble": [CENTRAL, CLOVER],
}


def _figuren(db, text):
    return set(db.get_call_text_figures(text))


def _hat_zeile(db, text):
    return db._conn.execute("SELECT 1 FROM call_text_mappings WHERE call_text = ?",
                            (text,)).fetchone() is not None


def _max_to(db, seq):
    return db._conn.execute("SELECT max_teaching_order FROM sequences WHERE id = ?",
                            (seq,)).fetchone()[0]


@pytest.fixture
def bestand(tmp_path, keep):
    """DB im Stand vor intern#129: Referenz v4, Marken der aelteren Heilungen gesetzt."""
    path = str(tmp_path / "t.db")
    d = keep(SongDatabase(path))
    seqs = {t: d.insert_sequence([t]) for t in
            [*VORHER, "Heads Face", "Triple Boxes Shake & Rattle", "Heads Boomerang"]}
    c = d._conn
    c.commit()
    c.execute("PRAGMA foreign_keys=OFF")
    c.execute("DELETE FROM call_text_figures_extra")
    c.execute("DELETE FROM call_text_mappings")
    for text, (main, *extra) in VORHER.items():
        c.execute("INSERT INTO call_text_mappings VALUES (?, ?, 'auto')", (text, main))
        c.executemany("INSERT INTO call_text_figures_extra VALUES (?, ?)",
                      [(text, e) for e in extra])
    c.execute("DELETE FROM call_programs WHERE teaching_order BETWEEN 100 AND 100.9")
    c.execute("DELETE FROM calls WHERE entity_id NOT IN (SELECT entity_id FROM call_programs)")
    c.execute("DELETE FROM app_meta WHERE key = 'call_text_corrections'")
    c.execute("UPDATE app_meta SET value = '4' WHERE key = 'reference_data_version'")
    c.execute("INSERT OR REPLACE INTO app_meta VALUES ('auto_mappings_backfilled', '1')")
    c.commit()
    d.recompute_sequence_max_to()
    d.close()
    return SimpleNamespace(path=path, seqs=seqs, open=lambda: keep(SongDatabase(path)))


def test_verwaiste_filler_und_falsche_figur_werden_umgehaengt(bestand):
    db = bestand.open()
    assert _figuren(db, "Face In") == {FACE}
    assert _figuren(db, "Heads Right & Left Thru & Backaway") == {
        "call_right_and_left_thru", FILLER}
    assert _figuren(db, "Stretch Reverse The Pass") == {
        "concept_stretch", "call_reverse_the_pass"}
    assert _figuren(db, "Face Left") == {FACE}
    assert _figuren(db, "Ends Face In") == {FACE}
    assert _figuren(db, "Clover And Central Scramble") == {
        CENTRAL, CLOVER, "call_scramble"}


def test_eigene_wahl_bleibt(bestand):
    db = bestand.open()
    assert _figuren(db, "Ends Face Out") == {CENTERS_IN}
    assert _figuren(db, "Centers Face In") == {CENTERS_IN, REACH_OUT}


def test_text_ohne_figur_wird_ungemappt(bestand):
    db = bestand.open()
    assert not _hat_zeile(db, "Flip The Top")
    assert "Flip The Top" in db.get_unmapped_call_texts_of_sequence(
        bestand.seqs["Flip The Top"])


def test_verwaister_text_ausserhalb_der_liste_bleibt_stehen(bestand):
    assert _hat_zeile(bestand.open(), "Unbekannter Text")


def test_ungemappte_texte_werden_ergaenzt(bestand):
    db = bestand.open()
    assert _figuren(db, "Heads Face") == {FACE}
    assert _figuren(db, "Triple Boxes Shake & Rattle") == {
        "concept_triple_box", "call_shake_and_rattle"}
    # nicht gelistet, aber Volltreffer auf eine Figur der neuen Referenz
    assert _figuren(db, "Heads Boomerang") == {"call_boomerang"}


def test_sequenzen_sind_beim_selben_start_eingestuft(bestand):
    db = bestand.open()
    assert _max_to(db, bestand.seqs["Face In"]) == pytest.approx(0.002)
    assert int(_max_to(db, bestand.seqs["Stretch Reverse The Pass"])) == 100
    assert _max_to(db, bestand.seqs["Flip The Top"]) is None


def test_zweiter_start_aendert_nichts(bestand):
    def stand(db):
        return [db._conn.execute(sql).fetchall() for sql in (
            "SELECT * FROM call_text_mappings ORDER BY call_text",
            "SELECT * FROM call_text_figures_extra ORDER BY call_text, entity_id",
            "SELECT id, max_teaching_order FROM sequences ORDER BY id",
            "SELECT * FROM app_meta ORDER BY key",
            "SELECT v FROM _band_cache_ver")]
    db = bestand.open()
    erster = stand(db)
    db.close()
    assert stand(bestand.open()) == erster


def test_spaetere_wahl_des_callers_ueberlebt_den_naechsten_start(bestand):
    db = bestand.open()
    db.set_call_text_figures("Face Left", [FILLER])
    db.set_call_text_figures("Ends Face In", [CENTERS_IN])
    db.close()
    db = bestand.open()
    assert _figuren(db, "Face Left") == {FILLER}
    assert _figuren(db, "Ends Face In") == {CENTERS_IN}


def test_bewusst_keine_figur_bleibt(bestand):
    """entity_id NULL heisst "bewusst keine Figur" (intern#79)."""
    import sqlite3
    c = sqlite3.connect(bestand.path)
    c.execute("INSERT INTO call_text_mappings VALUES ('Heads Face', NULL, 'manual')")
    c.commit()
    c.close()
    db = bestand.open()
    assert _hat_zeile(db, "Heads Face")
    assert _figuren(db, "Heads Face") == set()


def test_fehlschlag_wird_beim_naechsten_start_nachgeholt(bestand, monkeypatch):
    def _kaputt(*a):
        raise RuntimeError("Platte voll")
    with monkeypatch.context() as m:
        m.setattr(liste, "corrected_figures", _kaputt)
        db = bestand.open()
        assert _figuren(db, "Face Left") == {FILLER}     # nichts halb geschrieben
        db.close()
    db = bestand.open()
    assert _figuren(db, "Face In") == {FACE}
    assert _max_to(db, bestand.seqs["Face In"]) == pytest.approx(0.002)


def test_neue_referenz_ergaenzt_ungemappte_texte(bestand, monkeypatch):
    """Nebenpunkt aus intern#282: Das Auto-Mapping lief nur einmal je DB."""
    db = bestand.open()
    neu = db.insert_sequence(["Brandneuer Call"])
    db.close()
    real_load = json.load

    def load(fh, *a, **k):
        data = real_load(fh, *a, **k)
        if isinstance(data, dict) and "call_programs" in data:
            data["call_programs"].append({
                "entity_id": "call_brandneu", "teaching_order": 40.5,
                "program": "", "canonical_name": "Brandneuer Call"})
        return data
    monkeypatch.setattr(json, "load", load)
    monkeypatch.setattr(song_db, "REFERENCE_DATA_VERSION",
                        song_db.REFERENCE_DATA_VERSION + 1)
    db = bestand.open()
    assert _figuren(db, "Brandneuer Call") == {"call_brandneu"}
    assert _max_to(db, neu) == 40.5


def test_import_in_neue_db_nutzt_die_liste(tmp_path, keep):
    db = keep(SongDatabase(str(tmp_path / "neu.db")))
    seq = db.insert_sequence(["Face Your Partner"])
    assert db.backfill_auto_mappings() == 1
    assert _figuren(db, "Face Your Partner") == {FACE}
    assert _max_to(db, seq) == pytest.approx(0.002)


def _referenz():
    pfad = os.path.join(os.path.dirname(song_db.__file__), "reference_calls.json")
    with open(pfad, encoding="utf-8") as fh:
        return json.load(fh)


def test_alle_figuren_der_liste_stehen_in_der_referenz():
    ids = {r["entity_id"] for r in _referenz()["call_programs"]}
    genannt = set().union(*liste.FIGURES.values())
    for mengen in liste._REPLACEABLE.values():
        genannt |= set().union(*mengen)
    assert genannt <= ids


def test_umfang_der_liste():
    """63 verwaiste (ohne die zwei ohne Figur), 62 Face-Texte, 84 C3B-Varianten."""
    assert len(liste.FIGURES) == 63 + 62 + 84
    assert not liste.WITHOUT_FIGURE & set(liste.FIGURES)
    assert liste.corrected_figures("Reverse The Top Along", frozenset({SWAP_TOP})) == {
        "call_reverse_the_top", "call_along"}


def test_c3b_eintraege():
    ref = _referenz()
    assert ref["version"] == song_db.REFERENCE_DATA_VERSION
    c3b = [r for r in ref["call_programs"]
           if int(r["teaching_order"]) == 100 and r["entity_id"] != "separator_100"]
    assert len(c3b) == 15
    assert len({r["teaching_order"] for r in c3b}) == 15
