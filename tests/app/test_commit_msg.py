"""Tests fuer tools/check_commit_msg.py (Hook commit-msg und CI). GUI-frei."""
import importlib.util
import os
import shutil
import subprocess
from pathlib import Path

import pytest

_SPEC = importlib.util.spec_from_file_location(
    "check_commit_msg", Path(__file__).resolve().parents[2] / "tools" / "check_commit_msg.py"
)
check = importlib.util.module_from_spec(_SPEC)
_SPEC.loader.exec_module(check)


def test_ascii_message_ist_in_ordnung():
    assert check.bad_lines("Fix: Aenderung\n\nText -> mehr Text\n") == []


def test_umlaut_und_sonderzeichen_fallen_auf():
    assert check.bad_lines("Fix: Änderung\n\nA → B\nok") == ["Fix: Änderung", "A → B"]


def test_trailer_mit_namen_und_git_kommentare_zaehlen_nicht():
    message = ("Fix\n\nCo-Authored-By: Jörg <j@example.com>\n"
               "# Änderungen zum Commit:\n# ------ >8 ------\ndiff Ü\n")
    assert check.bad_lines(message) == []


def test_message_datei_liefert_den_exit_code(tmp_path, capsys):
    msg = tmp_path / "MSG"
    msg.write_text("Fix: Größe\n", encoding="utf-8")
    assert check.main([str(msg)]) == 1
    assert capsys.readouterr().out.isascii()
    msg.write_text("Fix: Groesse\n", encoding="utf-8")
    assert check.main([str(msg)]) == 0


def _git(repo, *args, env=None):
    subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@example.com",
                    "-c", "core.hooksPath=", "-c", "commit.gpgsign=false", *args],
                   cwd=repo, check=True, capture_output=True,
                   env=None if env is None else {**os.environ, **env})


def test_bereich_prueft_jeden_commit_aber_keine_merges(tmp_path):
    def commit(message):
        _git(tmp_path, "commit", "--allow-empty", "-m", message)

    _git(tmp_path, "init", "-q", "-b", "main")
    commit("Basis Ä")
    _git(tmp_path, "tag", "basis")
    _git(tmp_path, "switch", "-q", "-c", "zweig")
    commit("Gut")
    commit("Schlecht: Ü\n\n# Überschrift")
    _git(tmp_path, "switch", "-q", "main")
    commit("Auch gut")
    _git(tmp_path, "merge", "-q", "--no-ff", "-m", "Merge: Zweig für Ö", "zweig")

    found = check.check_range("basis..HEAD", since=0, cwd=tmp_path)
    # "#"-Zeilen sind in fertigen Commits Text: das "#" bleibt in der Meldung
    assert [line.strip() for _sha, line in found] == ["Schlecht: Ü", "# Überschrift"]
    # Commits vor dem Stichtag bleiben unbeanstandet.
    assert check.check_range("basis..HEAD", since=2**62, cwd=tmp_path) == []


# --- intern#289: Nacharbeiten aus dem Review zu #211 --------------------------

_ROOT = Path(__file__).resolve().parents[2]


def _repo(tmp_path):
    _git(tmp_path, "init", "-q", "-b", "main")
    _git(tmp_path, "commit", "--allow-empty", "-m", "Basis")
    _git(tmp_path, "tag", "basis")
    return tmp_path


def _dated(repo, message, author, committer):
    _git(repo, "commit", "--allow-empty", "-m", message,
         env={"GIT_AUTHOR_DATE": author, "GIT_COMMITTER_DATE": committer})


def test_stichtag_nach_autor_datum_rebase_bleibt_ausgenommen(tmp_path):
    """Ein Rebase erneuert nur das Committer-Datum: Der alte Commit bleibt
    ausgenommen, ein neuer wird geprueft (Default-Stichtag, kein since=)."""
    repo = _repo(tmp_path)
    _dated(repo, "Alt: Ä", "2026-11-20T12:00:00+00:00", "2026-12-02T12:00:00+00:00")
    _dated(repo, "Neu: Ö", "2026-12-01T12:00:00+00:00", "2026-12-02T12:00:00+00:00")
    found = check.check_range("basis..HEAD", cwd=repo)
    assert [line for _sha, line in found] == ["Neu: Ö"]


def test_ungueltiger_bereich_zeigt_gits_meldung(tmp_path, capsys, monkeypatch):
    repo = _repo(tmp_path)
    with pytest.raises(RuntimeError, match="gibtsnicht"):
        check.check_range("gibtsnicht..HEAD", cwd=repo)
    monkeypatch.chdir(repo)
    assert check.main(["--range", "gibtsnicht..HEAD"]) == 2
    out = capsys.readouterr().out
    assert "gibtsnicht" in out and out.isascii()


def test_ausgabe_zeigt_umlaute_als_escape(tmp_path, capsys, monkeypatch):
    monkeypatch.chdir(_repo(tmp_path))
    msg = tmp_path / "MSG"
    msg.write_text("Fix: Gräbe\n", encoding="utf-8")
    assert check.main([str(msg)]) == 1
    assert "Gr\\xe4be" in capsys.readouterr().out


def _merge(repo, message):
    _git(repo, "switch", "-q", "-c", "zweig")
    _git(repo, "commit", "--allow-empty", "-m", "Zweig")
    _git(repo, "switch", "-q", "main")
    _git(repo, "merge", "-q", "--no-ff", "-m", message, "zweig")


def test_amend_eines_merges_laesst_dessen_zeilen_durch(tmp_path, monkeypatch):
    repo = _repo(tmp_path)
    _merge(repo, "Merge: Zweig für Ö")
    monkeypatch.chdir(repo)
    msg = tmp_path / "MSG"
    msg.write_text("Merge: Zweig für Ö\n", encoding="utf-8")        # --amend, Text gleich
    assert check.main([str(msg)]) == 0
    msg.write_text("Merge: Zweig für Ö\n\nNeu: Ü\n", encoding="utf-8")
    assert check.main([str(msg)]) == 1                               # neue Zeile zaehlt


def test_commit_auf_einen_merge_wird_geprueft(tmp_path, monkeypatch):
    repo = _repo(tmp_path)
    _merge(repo, "Merge ohne Umlaut")
    monkeypatch.chdir(repo)
    msg = tmp_path / "MSG"
    msg.write_text("Fix: Größe\n", encoding="utf-8")
    assert check.main([str(msg)]) == 1


# --- Hook-Datei ---------------------------------------------------------------

_SH = shutil.which("sh")


def _hook(repo, message, path=None):
    hooks = repo / ".githooks"
    hooks.mkdir(exist_ok=True)
    shutil.copy(_ROOT / ".githooks" / "commit-msg", hooks / "commit-msg")
    (repo / "MSG").write_text(message, encoding="utf-8")
    env = dict(os.environ)
    if path is not None:
        env["PATH"] = path
    return subprocess.run([_SH, ".githooks/commit-msg", "MSG"], cwd=repo,
                          capture_output=True, env=env)


def _mit_skript(repo):
    (repo / "tools").mkdir(exist_ok=True)
    shutil.copy(_ROOT / "tools" / "check_commit_msg.py", repo / "tools")


@pytest.mark.skipif(_SH is None, reason="kein sh")
def test_hook_lehnt_umlaut_ab(tmp_path):
    repo = _repo(tmp_path)
    _mit_skript(repo)
    assert _hook(repo, "Fix: Größe\n").returncode == 1
    assert _hook(repo, "Fix: Groesse\n").returncode == 0


@pytest.mark.skipif(_SH is None, reason="kein sh")
def test_hook_ohne_skript_steigt_aus(tmp_path):
    """Alter Worktree ohne tools/check_commit_msg.py: nichts pruefen."""
    repo = _repo(tmp_path)
    assert _hook(repo, "Fix: Größe\n").returncode == 0


@pytest.mark.skipif(_SH is None, reason="kein sh")
def test_hook_ohne_python_warnt_und_laesst_durch(tmp_path):
    knapp = os.pathsep.join(sorted({os.path.dirname(_SH),
                                    os.path.dirname(shutil.which("git"))}))
    if any(shutil.which(c, path=knapp) for c in ("python", "python3", "py")):
        pytest.skip("Python liegt neben sh/git, PATH laesst sich nicht ausduennen")
    repo = _repo(tmp_path)
    _mit_skript(repo)
    proc = _hook(repo, "Fix: Größe\n", path=knapp)
    assert proc.returncode == 0
    assert b"kein Python" in proc.stderr
