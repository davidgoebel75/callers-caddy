"""tools/update_song_catalog.py: Pruefung und Diff (intern#126).

Der Git-/PR-Teil wird nicht ausgefuehrt; geprueft wird, was entscheidet, ob
ueberhaupt ein PR entsteht.
"""
import importlib.util
import pathlib

import pytest

_TOOL = pathlib.Path(__file__).resolve().parents[2] / "tools" / "update_song_catalog.py"
_spec = importlib.util.spec_from_file_location("update_song_catalog", _TOOL)
tool = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(tool)

HEADER = ",".join(tool.COLUMNS)


def _csv(path, lines, crlf=False):
    nl = "\r\n" if crlf else "\n"
    path.write_bytes((nl.join([HEADER, *lines]) + nl).encode("utf-8"))
    return path


@pytest.fixture
def target(tmp_path, monkeypatch):
    t = tmp_path / "repo" / "music_extended_data.csv"
    t.parent.mkdir()
    _csv(t, [f"Song {i},Lbl,L,{i},Patter,,,," for i in range(100)])
    monkeypatch.setattr(tool, "TARGET", t)
    return t


def test_falsche_spalten_werden_abgelehnt(tmp_path, target):
    src = tmp_path / "src.csv"
    src.write_text("Title,Label\nA,B\n", encoding="utf-8")
    rows, err = tool.validate(src)
    assert err and "Spalten" in err


def test_stark_geschrumpfter_katalog_wird_abgelehnt(tmp_path, target):
    src = _csv(tmp_path / "src.csv", [f"Song {i},Lbl,L,{i},Patter,,,," for i in range(50)])
    rows, err = tool.validate(src)
    assert err and "geschrumpft" in err


def test_zeilen_ohne_titel_oder_code_werden_abgelehnt(tmp_path, target):
    """Verschobene Scraper-Spalten (intern#319): Titel leer, Code im Label-Feld."""
    good = [f"Song {i},Lbl,L,{i},Patter,,,," for i in range(100)]
    for broken in (",CHIC-4108,Chic Recordings,,Easy,Patter,,,",   # Titel leer
                   "Titel,Lbl,,7,Patter,,,,"):                      # Label Code leer
        rows, err = tool.validate(_csv(tmp_path / "src.csv", good + [broken]))
        assert rows == [] and "ohne Song Title oder Label Code" in err


def test_zeile_ohne_nummer_ist_erlaubt(tmp_path, target):
    """Im Katalog gibt es echte Songs ohne Nummer - die bleiben gueltig."""
    good = [f"Song {i},Lbl,L,{i},Patter,,,," for i in range(100)]
    rows, err = tool.validate(_csv(tmp_path / "src.csv", good + ["Annie,10+1,10+1,,Patter,,,,"]))
    assert not err and len(rows) == 101


def test_diff_neu_und_entfallen(tmp_path, target):
    lines = [f"Song {i},Lbl,L,{i},Patter,,,," for i in range(1, 100)] + ["Neu,Lbl,L,500,Patter,,,,"]
    rows, err = tool.validate(_csv(tmp_path / "src.csv", lines))
    assert not err
    added, removed = tool.diff(rows)
    assert added == [("Neu", "L", "500")]
    assert removed == [("Song 0", "L", "0")]


def test_crlf_quelle_gilt_als_unveraendert(tmp_path, target):
    """Die Quelldatei hat CRLF, das Repo LF - inhaltlich gleich = kein PR."""
    src = _csv(tmp_path / "src.csv",
               [f"Song {i},Lbl,L,{i},Patter,,,," for i in range(100)], crlf=True)
    rows, err = tool.validate(src)
    assert not err
    assert tool._read(target)[1] == rows


def test_fmt_ohne_nummer():
    assert tool._fmt(("Annie’s Song", "10+1", "")) == "Annie’s Song (10+1)"
    assert tool._fmt(("Titel", "", "")) == "Titel"


def test_fehlermeldung_zeigt_rohwerte(tmp_path, target):
    good = [f"Song {i},Lbl,L,{i},Patter,,,," for i in range(100)]
    _rows, err = tool.validate(_csv(tmp_path / "src.csv",
                                    good + [",CHIC-4108,Chic Recordings,,Easy,Patter,,,"]))
    assert "Zeile 102: ,CHIC-4108,Chic Recordings,,Easy" in err


# --- kein zweiter Katalog-PR, solange einer offen ist (intern#319) ---------

def test_pick_catalog_pr_nimmt_aeltesten_katalog_pr():
    prs = [{"number": 260, "headRefName": "chore/song-catalog-2026-12-20", "url": "u260"},
           {"number": 252, "headRefName": "fix/song-catalog-validate-rows", "url": "u252"},
           {"number": 253, "headRefName": "chore/song-catalog-2026-12-17", "url": "u253"}]
    assert tool.pick_catalog_pr(prs)["number"] == 253
    assert tool.pick_catalog_pr([prs[1]]) is None
    assert tool.pick_catalog_pr([]) is None


class _FakeGit:
    """Zeichnet git-/gh-Aufrufe auf, statt sie auszufuehren."""

    def __init__(self):
        self.git, self.gh = [], []

    def run_git(self, *args, check=True):
        self.git.append(args)
        return "develop" if args[:2] == ("rev-parse", "--abbrev-ref") else ""

    def run_gh(self, *args):
        self.gh.append(args)
        import subprocess
        return subprocess.CompletedProcess(args, 0, stdout="https://pr/new", stderr="")


@pytest.fixture
def fake(tmp_path, target, monkeypatch):
    f = _FakeGit()
    monkeypatch.setattr(tool, "_git", f.run_git)
    monkeypatch.setattr(tool, "_gh", f.run_gh)
    monkeypatch.setattr(tool, "REPO_ROOT", target.parent.parent)
    src = _csv(tmp_path / "src.csv",
               [f"Song {i},Lbl,L,{i},Patter,,,," for i in range(100)] + ["Neu,Lbl,L,500,Patter,,,,"])
    monkeypatch.setattr("sys.argv", ["x", "--source", str(src)])
    f.src = src
    return f


OPEN_PR = {"number": 253, "headRefName": "chore/song-catalog-2026-12-17", "url": "u253"}


def test_offener_pr_mit_gleichem_inhalt_nichts_tun(fake, monkeypatch):
    monkeypatch.setattr(tool, "_open_catalog_pr", lambda: OPEN_PR)
    monkeypatch.setattr(tool, "_rows_on_branch", lambda b: tool._read(fake.src)[1])
    assert tool.main() == 0
    assert not any(a[0] in ("switch", "commit", "push") for a in fake.git)
    assert fake.gh == []


def test_offener_pr_mit_anderem_inhalt_wird_aktualisiert(fake, monkeypatch):
    monkeypatch.setattr(tool, "_open_catalog_pr", lambda: OPEN_PR)
    monkeypatch.setattr(tool, "_rows_on_branch", lambda b: [])
    assert tool.main() == 0
    branch = OPEN_PR["headRefName"]
    assert ("switch", "-C", branch, "--no-track", f"origin/{branch}") in fake.git
    assert ("push", "origin", branch) in fake.git
    assert [a[:2] for a in fake.gh] == [("pr", "edit")]      # kein "pr create"


def test_ohne_offenen_pr_neuer_pr(fake, monkeypatch):
    monkeypatch.setattr(tool, "_open_catalog_pr", lambda: None)
    assert tool.main() == 0
    assert [a[:2] for a in fake.gh] == [("pr", "create")]
