"""Abbrechen der ceder.net-Suche (intern#321): Das Ergebnis eines abgebrochenen
Laufs darf weder erscheinen noch beim naechsten Song landen."""
import threading
import time
from types import SimpleNamespace

import pytest
from PySide6.QtCore import QSettings
from PySide6.QtWidgets import QDialog, QMessageBox, QPushButton

import ceder_lookup
import potential_widget
from song_db import Song, SongDatabase

TITLES = {1: "Song A", 2: "Song B"}


class _Dialog(QDialog):
    """Trefferdialog, der den ersten Treffer uebernimmt."""
    def __init__(self, cands, info, title, label, parent=None):
        super().__init__(parent)
        self._cand = cands[0]

    def exec(self):
        return QDialog.Accepted

    def selected(self):
        return self._cand


@pytest.fixture
def ceder(qapp, keep, tmp_path, monkeypatch):
    """Widget mit zwei Songs ohne Lyrics; Suche und Download warten je Song
    auf ihr Tor, damit der Test die Reihenfolge bestimmt."""
    db = keep(SongDatabase(str(tmp_path / "t.db")))
    saved, messages = {}, []
    monkeypatch.setattr(db, "potential_singing_no_lyrics", lambda: [
        (i, t, "x.mp3") for i, t in TITLES.items() if i not in saved])
    monkeypatch.setattr(db, "get_by_id", lambda sid: Song(id=sid, title=TITLES[sid]))
    monkeypatch.setattr(db, "update_lyrics_file", saved.__setitem__)
    for name in ("information", "warning"):
        monkeypatch.setattr(QMessageBox, name, lambda *a, **k: messages.append(a[2]))
    search = {t: threading.Event() for t in TITLES.values()}
    download = {t: threading.Event() for t in TITLES.values()}

    def find(title, *a, **k):
        search[title].wait(10)
        return [SimpleNamespace(record_id=title)], {}

    def fetch(rid, version):
        download[rid].wait(10)
        return f"Cue Sheet {rid} " * 10
    monkeypatch.setattr(ceder_lookup, "load_labels", lambda *a, **k: {})
    monkeypatch.setattr(ceder_lookup, "find_candidates", find)
    monkeypatch.setattr(ceder_lookup, "fetch_cuesheet", fetch)
    monkeypatch.setattr(potential_widget, "_CederCandidateDialog", _Dialog)

    settings = QSettings(str(tmp_path / "t.ini"), QSettings.IniFormat)
    settings.setValue("network/ceder_lookup_enabled", "true")
    pw = keep(potential_widget.PotentialWidget(db, settings=settings))
    pw.paths = SimpleNamespace(app_dir=str(tmp_path), lyrics_dir=str(tmp_path / "lyrics"))
    pw.show()
    pw._start_goto("singing_no_lyrics")
    tw = pw._tab_widgets["singing_no_lyrics"]

    def start(row):
        tw["table"].selectRow(row)
        tw["btn_fix_sel"].click()

    def wait_for(cond):
        end = time.monotonic() + 8
        while not cond() and time.monotonic() < end:
            qapp.processEvents()
            time.sleep(0.005)
        assert cond()

    yield SimpleNamespace(pw=pw, saved=saved, messages=messages, search=search,
                          download=download, start=start, wait_for=wait_for,
                          lyrics=tmp_path / "lyrics")
    for gate in (*search.values(), *download.values()):
        gate.set()
    for worker in pw.running_workers():
        worker.wait()
    qapp.processEvents()


def test_abgebrochener_download_landet_nicht_beim_naechsten_song(ceder):
    ceder.search["Song A"].set()
    ceder.start(0)
    ceder.wait_for(lambda: ceder.pw._ceder_dl_worker is not None)
    old = ceder.pw._ceder_dl_worker
    ceder.pw._progress_dlg.findChild(QPushButton).click()
    assert old in ceder.pw.running_workers()      # Beenden wartet weiter auf ihn

    ceder.start(1)
    ceder.download["Song A"].set()
    ceder.wait_for(old.isFinished)
    ceder.search["Song B"].set()
    ceder.download["Song B"].set()
    ceder.wait_for(lambda: ceder.messages)
    assert list(ceder.saved) == [2]
    assert "Cue Sheet Song B" in (ceder.lyrics / ceder.saved[2]).read_text(encoding="utf-8")


def test_abgebrochene_suche_meldet_nichts(ceder):
    ceder.start(0)
    old = ceder.pw._ceder_worker
    ceder.pw._progress_dlg.findChild(QPushButton).click()
    ceder.search["Song A"].set()
    ceder.wait_for(old.isFinished)
    ceder.wait_for(lambda: not ceder.pw.running_workers())
    assert ceder.pw._ceder_dl_worker is None
    assert ceder.pw._progress_dlg is None
    assert not ceder.messages and not ceder.saved


def test_zaehler_stimmt_nach_dem_speichern(ceder):
    tabs, idx = ceder.pw._tabs, ceder.pw._tab_indices["singing_no_lyrics"]
    ceder.pw.refresh()
    assert tabs.tabText(idx).endswith("(2)")
    ceder.search["Song A"].set()
    ceder.download["Song A"].set()
    ceder.start(0)
    ceder.wait_for(lambda: ceder.messages)
    ceder.wait_for(lambda: tabs.tabText(idx).endswith("(1)"))
    assert list(ceder.saved) == [1]
