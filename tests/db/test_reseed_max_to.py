"""Nach einem Referenz-Update stimmt max_teaching_order (intern#282).

reseed_reference_data() ersetzt call_programs, rechnete die gespeicherte Ebene
der Sequenzen aber nicht nach: Der Limit-Filter arbeitete mit alten Werten.
Jeder Test oeffnet die DB neu, denn nachgerechnet wird beim Start.

Figuren aus der gebuendelten Referenz:
  Allemande Right  call_allemande_right  30.000402
  Allemande Thar   call_allemande_thar   29.0053, 40.0026
"""
import json

import pytest

import song_db
from song_db import SongDatabase

RIGHT_T, THAR_T = "Allemande Right", "Allemande Thar"
NEUE_TO = 59.5
RIGHT_TO = 30.000402


@pytest.fixture
def pfad(tmp_path, keep):
    """Fertig geheilte Bestands-DB mit zwei Sequenzen."""
    path = str(tmp_path / "t.db")
    d = keep(SongDatabase(path))
    d.set_call_text_mappings([(RIGHT_T, "call_allemande_right"),
                              (THAR_T, "call_allemande_thar")])
    d.insert_sequence([RIGHT_T, THAR_T])
    d.insert_sequence([RIGHT_T])
    d.recompute_sequence_max_to()
    d.close()
    return path


@pytest.fixture
def referenz_update(monkeypatch):
    """Neue Referenzversion, in der Allemande Thar spaeter gelehrt wird."""
    real_load = json.load

    def load(fh, *a, **k):
        data = real_load(fh, *a, **k)
        if isinstance(data, dict) and "call_programs" in data:
            for r in data["call_programs"]:
                if r["entity_id"] == "call_allemande_thar":
                    r["teaching_order"] = NEUE_TO
        return data
    monkeypatch.setattr(json, "load", load)
    monkeypatch.setattr(song_db, "REFERENCE_DATA_VERSION",
                        song_db.REFERENCE_DATA_VERSION + 1)


def _max_to(db):
    return [v for (v,) in db._conn.execute(
        "SELECT max_teaching_order FROM sequences ORDER BY id")]


def _zaehler(monkeypatch, name):
    """Zaehlt die Aufrufe einer SongDatabase-Methode."""
    calls = []
    real = getattr(SongDatabase, name)

    def wrapper(self, *a, **k):
        calls.append(name)
        return real(self, *a, **k)
    monkeypatch.setattr(SongDatabase, name, wrapper)
    return calls


def test_referenz_update_zieht_max_to_nach(pfad, keep, referenz_update):
    db = keep(SongDatabase(pfad))
    gespeichert = _max_to(db)
    assert gespeichert == [NEUE_TO, RIGHT_TO]
    db.recompute_sequence_max_to()
    assert _max_to(db) == gespeichert


def test_ohne_neue_version_wird_nicht_gerechnet(pfad, keep, monkeypatch):
    calls = _zaehler(monkeypatch, "recompute_sequence_max_to")
    keep(SongDatabase(pfad))
    assert calls == []


def test_fehler_beim_nachrechnen_wird_beim_naechsten_start_geheilt(
        pfad, keep, referenz_update, monkeypatch):
    """Der Start laeuft trotz Fehler durch. Danach wird nur nachgerechnet,
    der Reseed samt DB-Backup laeuft nicht noch einmal."""
    def kaputt(self, *a, **k):
        raise RuntimeError("Test")
    with monkeypatch.context() as m:
        m.setattr(SongDatabase, "recompute_sequence_max_to", kaputt)
        keep(SongDatabase(pfad)).close()

    backups = _zaehler(monkeypatch, "_backup_before_reseed")
    db = keep(SongDatabase(pfad))

    assert _max_to(db) == [NEUE_TO, RIGHT_TO]
    assert backups == []


def test_abbruch_mitten_im_nachrechnen_laesst_keine_transaktion_offen(
        pfad, keep, referenz_update, monkeypatch):
    """Sonst ist die DB fuer jede zweite Verbindung gesperrt."""
    def halb(self, *a, **k):
        self._conn.execute("UPDATE sequences SET max_teaching_order = 1")
        raise RuntimeError("Test")
    monkeypatch.setattr(SongDatabase, "recompute_sequence_max_to", halb)
    db = keep(SongDatabase(pfad))

    assert not db._conn.in_transaction
    assert 1 not in _max_to(db)
