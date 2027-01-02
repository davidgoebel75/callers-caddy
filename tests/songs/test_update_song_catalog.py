"""tools/update_song_catalog.py: Pruefung und Diff (intern#126).

gh wird nie ausgefuehrt. Git laeuft nur in den Tests mit der Fixture "klon"
echt, in einem Wegwerf-Klon mit lokalem Remote.
"""
import importlib.util
import pathlib
import subprocess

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
    added, removed = tool.diff(tool._read(target)[1], rows)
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


@pytest.mark.parametrize("broken", [
    "Kurz,Lbl,LBL",                                 # abgeschnitten
    "Kurz",                                         # schon der Label Code fehlt
    "Song 7,Lbl,L,7,Patter,,,",                     # eine Spalte zu wenig
    "Song 7,Lbl,L,7,Patter,,,,,zu viel",            # eine Spalte zu viel
])
def test_falsche_spaltenzahl_wird_abgelehnt(tmp_path, target, broken):
    """Zu kurze Zeilen liessen diff() abstuerzen (intern#323)."""
    good = [f"Song {i},Lbl,L,{i},Patter,,,," for i in range(100)]
    rows, err = tool.validate(_csv(tmp_path / "src.csv", good + [broken]))
    assert rows == [] and "falscher Spaltenzahl" in err
    assert f"Zeile 102: {broken}" in err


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
        self.develop = ""

    def run_git(self, *args, check=True):
        self.git.append(args)
        if args[0] == "show":
            return self.develop
        return "develop" if args[:2] == ("rev-parse", "--abbrev-ref") else ""

    def run_gh(self, *args):
        self.gh.append(args)
        return subprocess.CompletedProcess(args, 0, stdout="https://pr/new", stderr="")


@pytest.fixture
def fake(tmp_path, target, monkeypatch):
    f = _FakeGit()
    f.develop = target.read_text(encoding="utf-8")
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
    monkeypatch.setattr(tool, "_rows_on_branch", lambda b: tool._read(fake.src if b == OPEN_PR["headRefName"] else tool.TARGET)[1])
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


# --- Fehlerfaelle mit echtem Git (intern#323) -------------------------------

REL = "music-extended-data/music_extended_data.csv"
OLD = [f"Song {i},Lbl,L,{i},Patter,,,," for i in range(100)]
NEW = OLD + ["Neu,Lbl,L,500,Patter,,,,"]


def _run(cwd, *args):
    return subprocess.run(["git", *args], cwd=cwd, check=True, capture_output=True,
                          text=True, encoding="utf-8").stdout.strip()


@pytest.fixture
def klon(tmp_path, monkeypatch):
    """Klon auf develop mit altem Katalog; origin ist ein lokales Bare-Repo."""
    for who in ("AUTHOR", "COMMITTER"):
        monkeypatch.setenv(f"GIT_{who}_NAME", "Test")
        monkeypatch.setenv(f"GIT_{who}_EMAIL", "test@example.invalid")
    remote, work = tmp_path / "remote.git", tmp_path / "klon"
    _run(tmp_path, "init", "--bare", "-b", "develop", str(remote))
    _run(tmp_path, "clone", str(remote), str(work))
    _run(work, "switch", "-C", "develop")
    (work / REL).parent.mkdir()
    _csv(work / REL, OLD)
    _run(work, "add", ".")
    _run(work, "commit", "-m", "alt")
    _run(work, "push", "-u", "origin", "develop")
    monkeypatch.setattr(tool, "REPO_ROOT", work)
    monkeypatch.setattr(tool, "TARGET", work / REL)
    src = _csv(tmp_path / "src.csv", NEW, crlf=True)
    monkeypatch.setattr("sys.argv", ["x", "--source", str(src)])
    return work


def _gh_verboten(*args):
    raise AssertionError(f"gh aufgerufen: {args}")


def _katalog_branches(work):
    return _run(work, "branch", "--list", "chore/song-catalog-*", "--format=%(refname:short)")


def _neuen_katalog_mergen(work):
    """Neuer Katalog ist in origin/develop, lokal aber noch nicht gepullt."""
    _csv(work / REL, NEW)
    _run(work, "commit", "-am", "neu")
    _run(work, "push", "origin", "develop")
    _run(work, "reset", "--hard", "HEAD~1")
    _run(work, "update-ref", "refs/remotes/origin/develop", "HEAD")


def test_schon_gemergt_aber_nicht_gepullt(klon, monkeypatch, capsys):
    _neuen_katalog_mergen(klon)
    monkeypatch.setattr(tool, "_gh", _gh_verboten)
    assert tool.main() == 0
    assert "Schon in develop" in capsys.readouterr().out
    assert _katalog_branches(klon) == ""


def test_zaehlung_gegen_origin_develop(klon, monkeypatch, tmp_path, capsys):
    """Lokal fehlen zwei Songs, origin/develop nur einer."""
    _neuen_katalog_mergen(klon)
    src = _csv(tmp_path / "src2.csv", NEW + ["Neuer,Lbl,L,501,Patter,,,,"])
    monkeypatch.setattr("sys.argv", ["x", "--source", str(src), "--dry-run"])
    assert tool.main() == 0
    out = capsys.readouterr().out
    assert "+1/-0, 102 Songs" in out and "+ Neuer (L 501)" in out


@pytest.mark.parametrize("offline", [False, True])
def test_no_pr_ohne_gh(klon, monkeypatch, capsys, offline):
    monkeypatch.setattr(tool, "_gh", _gh_verboten)
    monkeypatch.setattr("sys.argv", ["x", "--source", str(klon.parent / "src.csv"), "--no-pr"])
    if offline:
        _run(klon, "remote", "set-url", "origin", str(klon.parent / "weg.git"))
    assert tool.main() == 0
    assert ("zuletzt geholten" in capsys.readouterr().out) == offline
    branch = _katalog_branches(klon)
    assert "Neu,Lbl,L,500" in _run(klon, "show", f"{branch}:{REL}")
    assert _run(klon, "branch", "--show-current") == "develop"


def test_ohne_verbindung_bricht_normaler_lauf_ab(klon, monkeypatch):
    monkeypatch.setattr(tool, "_gh", _gh_verboten)
    _run(klon, "remote", "set-url", "origin", str(klon.parent / "weg.git"))
    assert tool.main() == 2
    assert _katalog_branches(klon) == ""


def test_fehlendes_gh_gibt_verstaendliche_meldung(klon, monkeypatch, capsys):
    echt = subprocess.run

    def ohne_gh(cmd, *args, **kw):
        if cmd[0] == "gh":
            raise FileNotFoundError(cmd[0])
        return echt(cmd, *args, **kw)

    monkeypatch.setattr(tool.subprocess, "run", ohne_gh)
    assert tool.main() == 2
    assert "'gh' nicht gefunden" in capsys.readouterr().out
    assert _katalog_branches(klon) == ""
