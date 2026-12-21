"""Version ohne `import main` (intern#321): die ceder.net-Suche hing, weil der
Import im Worker-Thread main.py erneut ausfuehrte und der Doppelstart-Schutz den
Thread per sys.exit() beendete, ohne dass ein Signal kam."""
import sys
import zipfile

import pytest

import ceder_lookup
import diagnose_center
import potential_widget
from caddy import app_version


@pytest.fixture
def main_gesperrt(monkeypatch):
    """Wie im laufenden Programm: `import main` endet im Doppelstart-Schutz."""
    class _Sperre:
        def find_spec(self, name, path=None, target=None):
            if name == "main":
                raise SystemExit(0)
            return None
    monkeypatch.delitem(sys.modules, "main", raising=False)
    monkeypatch.setattr(sys, "meta_path", [_Sperre(), *sys.meta_path])
    monkeypatch.setattr(app_version, "_version", "9.8.7")


def test_main_meldet_seine_version_an():
    import main
    assert app_version.app_version() == main.__version__


def test_ceder_suche_meldet_ergebnis(qapp, main_gesperrt, monkeypatch):
    versions = []
    monkeypatch.setattr(ceder_lookup, "load_labels",
                        lambda path, version: versions.append(version) or {})
    monkeypatch.setattr(ceder_lookup, "find_candidates",
                        lambda t, l, labels, version: (versions.append(version) or [], {}))
    worker = potential_widget._CederLookupWorker("Titel", "", "")
    results = []
    worker.finished_ok.connect(lambda cands, info: results.append(cands))
    worker.run()
    assert results == [[]]
    assert versions == ["9.8.7", "9.8.7"]


def test_ceder_download_meldet_ergebnis(qapp, main_gesperrt, monkeypatch):
    versions = []
    monkeypatch.setattr(ceder_lookup, "fetch_cuesheet",
                        lambda rid, version: versions.append(version) or "<p>" + "x" * 40 + "</p>")
    worker = potential_widget._CederDownloadWorker("1", "Titel")
    results = []
    worker.finished_ok.connect(lambda html, rid: results.append(rid))
    worker.run()
    assert results == ["1"]
    assert versions == ["9.8.7"]


def test_diagnose_nennt_die_version(keep, main_gesperrt, tmp_path):
    keep(diagnose_center.SystemSnapshotTest(str(tmp_path))).run_test()
    keep(diagnose_center.BundleTest(str(tmp_path))).run_test()
    out = tmp_path / "logs" / "diagnose"
    snapshot = next(p for p in out.iterdir() if p.suffix != ".zip")
    assert "v9.8.7" in snapshot.read_text(encoding="utf-8")
    with zipfile.ZipFile(next(out.glob("*.zip"))) as zf:
        assert "v9.8.7" in zf.read("VERSION.txt").decode("utf-8")
