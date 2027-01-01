"""Gleichnamige Song-Dateien (intern#245): Re-index-Regeln, Warnung am
Datei-Button "..." in den Song-Daten und die Liste nach dem Re-index."""
import os
import stat
from types import SimpleNamespace

import pytest
from PySide6.QtWidgets import QMessageBox, QWidget

import main
import songdata_widget
from caddy.songs import song_files
from caddy.songs.same_name_dialog import SameNameDialog
from path_manager import PathManager


class _Paths(PathManager):
    """Echte Pfadregeln, Musikpfade ohne INI."""

    def __init__(self, *dirs):
        self._dirs = [str(d) for d in dirs]

    music_dirs = property(lambda self: self._dirs)
    music_dir = property(lambda self: self._dirs[0])


@pytest.fixture
def slots(tmp_path):
    one, two = tmp_path / "eins", tmp_path / "zwei"
    one.mkdir()
    two.mkdir()
    return one, two


def _file(folder, rel):
    path = folder / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(str(path), encoding="utf-8")
    return str(path)


def _match(filename, *dirs):
    index = song_files.build_index([str(d) for d in dirs])
    return song_files.match_songs(
        [(1, filename)], index, _Paths(*dirs).find_song_file)


# ---- Re-index ----

def test_eindeutige_datei_im_unterordner_wird_zugeordnet(slots):
    _file(slots[1], "Patter/a.mp3")
    assert _match("a.mp3", *slots) == ([(1, "Patter/a.mp3")], [], 0)


def test_gleicher_pfad_in_zwei_musikpfaden_wird_gemeldet(slots):
    first, second = _file(slots[0], "a.mp3"), _file(slots[1], "a.mp3")
    updates, [entry], missing = _match("a.mp3", *slots)
    assert (updates, missing) == ([], 0)
    assert entry.files == (first, second)
    assert song_files.same_file(entry.played, first)


def test_song_mit_ordnerangabe_wird_auch_geprueft(slots):
    first = _file(slots[0], "P/a.mp3")
    _file(slots[1], "P/a.mp3")
    _file(slots[1], "Q/a.mp3")    # anderer Ordner: keine Verwechslung
    _updates, [entry], _missing = _match("P\\a.mp3", *slots)
    assert len(entry.files) == 2
    assert song_files.same_file(entry.played, first)


def test_verschiedene_ordner_werden_nicht_geraten(slots):
    _file(slots[0], "P/a.mp3")
    _file(slots[0], "Q/a.mp3")
    updates, [entry], _missing = _match("a.mp3", *slots)
    assert updates == [] and entry.played == ""


def test_gleicher_unterordner_wird_zugeordnet_und_gemeldet(slots):
    """Der Song wird wie bisher abspielbar, die Doppelung steht in der Liste."""
    first = _file(slots[0], "P/a.mp3")
    _file(slots[1], "P/a.mp3")
    updates, [entry], _missing = _match("a.mp3", *slots)
    assert updates == [(1, "P/a.mp3")]
    assert song_files.same_file(entry.played, first)


def test_ueberlappende_musikpfade_sind_keine_doppelung(slots):
    _file(slots[0], "P/a.mp3")
    assert _match("a.mp3", slots[0] / "P", slots[0]) == ([], [], 0)


def test_reindex_wechselt_die_gespielte_datei_nicht(slots):
    """Musikpfade N, M, M/P: 'a.mp3' spielt M/P/a.mp3, 'P/a.mp3' waere
    N/P/a.mp3."""
    n, m = slots
    other, played = _file(n, "P/a.mp3"), _file(m, "P/a.mp3")
    updates, [entry], missing = _match("a.mp3", n, m, m / "P")
    assert (updates, missing) == ([], 0)
    assert (entry.filename, entry.files) == ("a.mp3", (other, played))
    assert song_files.same_file(entry.played, played)


def test_ueberlappende_musikpfade_umschreiben_bei_gleicher_datei(slots):
    _file(slots[0], "P/a.mp3")
    assert _match("a.mp3", slots[0], slots[0] / "P") == ([(1, "P/a.mp3")], [], 0)


def test_fehlende_datei_und_abbruch(slots):
    assert _match("a.mp3", *slots) == ([], [], 1)
    assert song_files.build_index(
        [str(slots[0])], cancelled=lambda: True) is None


# ---- Datei-Button "..." ----

def test_pruefung_der_gewaehlten_datei(slots, tmp_path):
    first, second = _file(slots[0], "a.mp3"), _file(slots[1], "a.mp3")
    only, outside = _file(slots[1], "b.mp3"), _file(tmp_path, "c.mp3")
    paths = _Paths(*slots)
    assert song_files.check_chosen_file(paths, first) == (None, "")
    assert song_files.check_chosen_file(paths, only) == (None, "")
    problem, played = song_files.check_chosen_file(paths, second)
    assert problem == song_files.SHADOWED
    assert song_files.same_file(played, first)
    assert song_files.check_chosen_file(paths, outside)[0] == song_files.OUTSIDE
    # Geplante Kopien gibt es noch nicht, dort zaehlt der Ort
    assert song_files.check_chosen_file(
        paths, str(slots[1] / "neu.mp3")) == (None, "")
    assert song_files.check_chosen_file(
        paths, str(tmp_path / "neu.mp3"))[0] == song_files.OUTSIDE


class _SongData(QWidget):
    _browse_audio_file = songdata_widget.SongDataWidget._browse_audio_file

    def __init__(self, paths, owner=None):
        super().__init__()
        self.paths = paths
        self._current_song = SimpleNamespace(id=1, filename="alt.mp3")
        self.saved, self.loaded = [], []
        self.db = SimpleNamespace(
            get_by_filename=lambda _f: owner,
            update_filename=lambda sid, f: self.saved.append((sid, f)))
        self.edit_filename = SimpleNamespace(setText=lambda _t: None)
        self.on_file_changed = self.loaded.append


@pytest.fixture
def choose(monkeypatch):
    """choose(widget, datei, antwort) -> wie oft gewarnt wurde."""
    def run(widget, path, answer):
        asked = []

        def fake_exec(msg):
            asked.append(msg.text())
            role = (QMessageBox.AcceptRole if answer
                    else QMessageBox.RejectRole)
            next(b for b in msg.buttons() if msg.buttonRole(b) == role).click()

        monkeypatch.setattr(songdata_widget.QFileDialog, "getOpenFileName",
                            lambda *a, **k: (path, ""))
        monkeypatch.setattr(QMessageBox, "exec", fake_exec)
        widget._browse_audio_file()
        assert widget._loading is False
        return asked
    return run


def test_verdeckte_datei_warnt_und_abbrechen_aendert_nichts(slots, choose, keep):
    first, second = _file(slots[0], "a.mp3"), _file(slots[1], "a.mp3")
    w = keep(_SongData(_Paths(*slots)))
    [text] = choose(w, second, False)
    assert os.path.normpath(first) in text and os.path.normpath(second) in text
    assert w.saved == [] and w.loaded == []


def test_trotzdem_zuordnen(slots, tmp_path, choose, keep):
    w = keep(_SongData(_Paths(*slots)))
    assert len(choose(w, _file(tmp_path, "c.mp3"), True)) == 1
    assert w.saved == [(1, "c.mp3")] and len(w.loaded) == 1


def test_auffindbare_datei_ohne_rueckfrage(slots, choose, keep):
    w = keep(_SongData(_Paths(*slots)))
    assert choose(w, _file(slots[1], "P/b.mp3"), False) == []
    assert w.saved == [(1, "P/b.mp3")]


def _allow_copy(monkeypatch):
    monkeypatch.setattr(QMessageBox, "question",
                        lambda *a, **k: QMessageBox.Yes)


def test_kopie_bekommt_in_allen_musikpfaden_freien_namen(
        slots, choose, keep, monkeypatch):
    _allow_copy(monkeypatch)
    _file(slots[0], "a_copy1.mp3")
    w = keep(_SongData(_Paths(*slots), SimpleNamespace(id=2, title="B")))
    assert choose(w, _file(slots[1], "a.mp3"), False) == []
    assert w.saved == [(1, "a_copy2.mp3")]


def test_kopie_ausserhalb_entsteht_erst_nach_der_warnung(
        slots, tmp_path, choose, keep, monkeypatch):
    """Vorher kopiert, liess sich eine schreibgeschuetzte Datei nicht wieder
    loeschen, und _loading blieb stehen."""
    _allow_copy(monkeypatch)
    w = keep(_SongData(_Paths(*slots), SimpleNamespace(id=2, title="B")))
    source, copy = _file(tmp_path, "a.mp3"), tmp_path / "a_copy1.mp3"
    os.chmod(source, stat.S_IREAD)
    try:
        assert len(choose(w, source, False)) == 1
        assert w.saved == [] and os.path.exists(source) and not copy.exists()
        assert len(choose(w, source, True)) == 1
        assert w.saved == [(1, "a_copy1.mp3")] and copy.exists()
    finally:
        for path in (source, copy):
            if os.path.exists(path):
                os.chmod(path, stat.S_IWRITE)


def test_fehler_beim_kopieren_laesst_das_speichern_frei(
        slots, choose, keep, monkeypatch):
    _allow_copy(monkeypatch)
    w = keep(_SongData(_Paths(*slots), SimpleNamespace(id=2, title="B")))

    def fail(*_a):
        raise PermissionError("voll")
    monkeypatch.setattr("shutil.copy2", fail)
    with pytest.raises(PermissionError):
        choose(w, _file(slots[0], "a.mp3"), True)
    assert w._loading is False and w.saved == []


# ---- Meldung nach dem Re-index ----

def test_liste_markiert_die_gespielte_datei(keep):
    entries = [
        song_files.SameNameFiles(1, "a.mp3", ("X/a.mp3", "Y/a.mp3"), "X/a.mp3"),
        song_files.SameNameFiles(2, "b.mp3", ("X/P/b.mp3", "X/Q/b.mp3"), "")]
    dlg = keep(SameNameDialog("Zusammenfassung", entries, {1: "Titel A"}))
    a, b = dlg.tree.topLevelItem(0), dlg.tree.topLevelItem(1)
    assert "Titel A" in a.text(0) and "b.mp3" in b.text(0)
    assert [a.child(i).font(0).bold() for i in range(a.childCount())] == [True, False]
    assert b.childCount() == 3    # zwei Dateien und "keine wird gefunden"


def test_reindex_zeigt_die_liste_nur_bei_treffern(monkeypatch):
    shown, boxes = [], []
    monkeypatch.setattr(main, "show_same_name_files",
                        lambda _p, _s, entries, titles: shown.append((entries, titles)))
    monkeypatch.setattr(main.QMessageBox, "information",
                        lambda *a, **k: boxes.append(a))
    win = SimpleNamespace(db=SimpleNamespace(
        get_all=lambda: [SimpleNamespace(id=1, title="A")]))
    main.P29MainWindow._on_reindex_done(win, [], [], 0)
    assert len(boxes) == 1 and shown == []
    main.P29MainWindow._on_reindex_done(win, [], ["eintrag"], 0)
    assert len(boxes) == 1 and shown == [(["eintrag"], {1: "A"})]


def test_worker_liefert_das_ergebnis(slots, qapp):
    _file(slots[0], "P/a.mp3")
    worker = main._ReindexWorker([(1, "a.mp3")], _Paths(*slots))
    got = []
    worker.finished.connect(lambda *a: got.append(a))
    worker.run()
    assert got == [([(1, "P/a.mp3")], [], 0)]
