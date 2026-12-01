"""Tests fuer tools/check_commit_msg.py (Hook commit-msg und CI). GUI-frei."""
import importlib.util
import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

_SPEC = importlib.util.spec_from_file_location(
    "check_commit_msg", Path(__file__).resolve().parents[2] / "tools" / "check_commit_msg.py"
)
check = importlib.util.module_from_spec(_SPEC)
_SPEC.loader.exec_module(check)


def test_ascii_message_passes():
    assert check.bad_lines("Fix: Aenderung\n\nText -> mehr Text\n") == []


def test_umlauts_and_symbols_are_reported():
    assert check.bad_lines("Fix: Änderung\n\nA → B\nok") == ["Fix: Änderung", "A → B"]


def test_name_trailers_and_git_comments_are_ignored():
    message = ("Fix\n\nCo-Authored-By: Jörg <j@example.com>\n"
               "# Änderungen zum Commit:\n# ------ >8 ------\ndiff Ü\n")
    assert check.bad_lines(message) == []


def test_message_file_sets_exit_code(tmp_path, capsys):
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


def test_range_checks_every_commit_but_no_merges(tmp_path):
    def commit(message):
        _git(tmp_path, "commit", "--allow-empty", "-m", message)

    _git(tmp_path, "init", "-q", "-b", "main")
    commit("Basis Ä")
    _git(tmp_path, "tag", "basis")
    _git(tmp_path, "switch", "-q", "-c", "branch")
    commit("Gut")
    commit("Schlecht: Ü\n\n# Überschrift")
    _git(tmp_path, "switch", "-q", "main")
    commit("Auch gut")
    _git(tmp_path, "merge", "-q", "--no-ff", "-m", "Merge: Zweig für Ö", "branch")

    found = check.check_range("basis..HEAD", since=0, cwd=tmp_path)
    # "#"-Zeilen sind in fertigen Commits Text: das "#" bleibt in der Meldung
    assert [line.strip() for _sha, line in found] == ["Schlecht: Ü", "# Überschrift"]
    # Commits vor dem Stichtag bleiben unbeanstandet.
    assert check.check_range("basis..HEAD", since=2**62, cwd=tmp_path) == []


# --- intern#289: Nacharbeiten aus dem Review zu #211 --------------------------

_ROOT = Path(__file__).resolve().parents[2]


def _repo(tmp_path):
    tmp_path.mkdir(exist_ok=True)
    _git(tmp_path, "init", "-q", "-b", "main")
    _git(tmp_path, "commit", "--allow-empty", "-m", "Basis")
    _git(tmp_path, "tag", "basis")
    return tmp_path


def _dated(repo, message, author, committer):
    _git(repo, "commit", "--allow-empty", "-m", message,
         env={"GIT_AUTHOR_DATE": author, "GIT_COMMITTER_DATE": committer})


def test_cutoff_uses_author_date_rebase_stays_exempt(tmp_path):
    """Ein Rebase erneuert nur das Committer-Datum: Der alte Commit bleibt
    ausgenommen, ein neuer wird geprueft (Default-Stichtag, kein since=)."""
    repo = _repo(tmp_path)
    _dated(repo, "Alt: Ä", "2026-11-20T12:00:00+00:00", "2026-12-02T12:00:00+00:00")
    _dated(repo, "Neu: Ö", "2026-12-01T12:00:00+00:00", "2026-12-02T12:00:00+00:00")
    found = check.check_range("basis..HEAD", cwd=repo)
    assert [line for _sha, line in found] == ["Neu: Ö"]


def test_invalid_range_shows_git_message(tmp_path, capsys, monkeypatch):
    repo = _repo(tmp_path)
    with pytest.raises(RuntimeError, match="gibtsnicht"):
        check.check_range("gibtsnicht..HEAD", cwd=repo)
    monkeypatch.chdir(repo)
    assert check.main(["--range", "gibtsnicht..HEAD"]) == 2
    out = capsys.readouterr().out
    assert "gibtsnicht" in out and out.isascii()


def test_output_escapes_umlauts(tmp_path, capsys, monkeypatch):
    monkeypatch.chdir(_repo(tmp_path))
    msg = tmp_path / "MSG"
    msg.write_text("Fix: Gräbe\n", encoding="utf-8")
    assert check.main([str(msg)]) == 1
    assert "Gr\\xe4be" in capsys.readouterr().out


def _merge(repo, message):
    _git(repo, "switch", "-q", "-c", "branch")
    _git(repo, "commit", "--allow-empty", "-m", "Zweig")
    _git(repo, "switch", "-q", "main")
    _git(repo, "merge", "-q", "--no-ff", "-m", message, "branch")


def _mark_reused(repo):
    """Was prepare-commit-msg bei --amend hinterlegt: die ID von HEAD."""
    head = subprocess.run(["git", "rev-parse", "HEAD"], cwd=repo, check=True,
                          capture_output=True, text=True).stdout.strip()
    (repo / ".git" / check.REUSED_MARKER).write_text(head + "\n", encoding="ascii")


def test_amend_of_merge_keeps_its_lines_exempt(tmp_path, monkeypatch):
    repo = _repo(tmp_path)
    _merge(repo, "Merge: Zweig für Ö")
    _mark_reused(repo)
    monkeypatch.chdir(repo)
    msg = tmp_path / "MSG"
    msg.write_text("Merge: Zweig für Ö\n", encoding="utf-8")        # --amend, Text gleich
    assert check.main([str(msg)]) == 0
    msg.write_text("Merge: Zweig für Ö\n\nNeu: Ü\n", encoding="utf-8")
    assert check.main([str(msg)]) == 1                               # neue Zeile zaehlt


def test_commit_on_top_of_merge_is_checked(tmp_path, monkeypatch):
    repo = _repo(tmp_path)
    _merge(repo, "Merge ohne Umlaut")
    monkeypatch.chdir(repo)
    msg = tmp_path / "MSG"
    msg.write_text("Fix: Größe\n", encoding="utf-8")
    assert check.main([str(msg)]) == 1


def test_commit_on_top_of_merge_copying_a_merge_line_is_checked(tmp_path, monkeypatch):
    """Ohne Marke (kein --amend) zaehlt auch eine wortgleich uebernommene Zeile
    des Merges (Review zu #215)."""
    repo = _repo(tmp_path)
    _merge(repo, "Merge: Zweig für Ö")
    monkeypatch.chdir(repo)
    msg = tmp_path / "MSG"
    msg.write_text("Fix\n\nMerge: Zweig für Ö\n", encoding="utf-8")
    assert check.main([str(msg)]) == 1


def test_stale_marker_of_another_head_is_ignored(tmp_path, monkeypatch):
    repo = _repo(tmp_path)
    (repo / ".git" / check.REUSED_MARKER).write_text("0" * 40, encoding="ascii")
    _merge(repo, "Merge: Zweig für Ö")
    monkeypatch.chdir(repo)
    msg = tmp_path / "MSG"
    msg.write_text("Merge: Zweig für Ö\n", encoding="utf-8")
    assert check.main([str(msg)]) == 1


def test_merge_lines_ignore_log_output_encoding(tmp_path):
    """i18n.logOutputEncoding=ISO-8859-1 darf die Zeilen nicht verfaelschen."""
    repo = _repo(tmp_path)
    _merge(repo, "Merge: Zweig für Ö")
    _git(repo, "config", "i18n.logOutputEncoding", "ISO-8859-1")
    _mark_reused(repo)
    assert "Merge: Zweig für Ö" in check.merge_head_lines(cwd=repo)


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


def _with_script(repo):
    (repo / "tools").mkdir(exist_ok=True)
    shutil.copy(_ROOT / "tools" / "check_commit_msg.py", repo / "tools")


@pytest.mark.skipif(_SH is None, reason="kein sh")
def test_hook_rejects_umlaut(tmp_path):
    repo = _repo(tmp_path)
    _with_script(repo)
    assert _hook(repo, "Fix: Größe\n").returncode == 1
    assert _hook(repo, "Fix: Groesse\n").returncode == 0


@pytest.mark.skipif(_SH is None, reason="kein sh")
def test_hook_without_script_exits(tmp_path):
    """Alter Worktree ohne tools/check_commit_msg.py: nichts pruefen."""
    repo = _repo(tmp_path)
    assert _hook(repo, "Fix: Größe\n").returncode == 0


@pytest.mark.skipif(_SH is None, reason="kein sh")
def test_hook_without_python_warns_and_passes(tmp_path):
    narrow = os.pathsep.join(sorted({os.path.dirname(_SH),
                                    os.path.dirname(shutil.which("git"))}))
    if any(shutil.which(c, path=narrow) for c in ("python", "python3", "py")):
        pytest.skip("Python liegt neben sh/git, PATH laesst sich nicht ausduennen")
    repo = _repo(tmp_path)
    _with_script(repo)
    proc = _hook(repo, "Fix: Größe\n", path=narrow)
    assert proc.returncode == 0
    assert b"kein Python" in proc.stderr


def _fake_bin(tmp_path, name, body):
    """Ausfuehrbares sh-Skript als Stellvertreter fuer ein Programm im PATH."""
    bindir = tmp_path / "bin"
    bindir.mkdir(exist_ok=True)
    exe = bindir / name
    exe.write_text("#!/bin/sh\n" + body + "\n", encoding="ascii", newline="\n")
    exe.chmod(0o755)
    return bindir


def _narrow_path(*extra):
    return os.pathsep.join([*map(str, extra), *sorted({os.path.dirname(_SH),
                                                       os.path.dirname(shutil.which("git"))})])


@pytest.mark.skipif(_SH is None, reason="kein sh")
def test_hook_skips_broken_python_alias(tmp_path):
    """Store-Alias "python" ohne Python: nicht aufrufen, sondern warnen
    (Review zu #215)."""
    if any(shutil.which(c, path=_narrow_path()) for c in ("python", "python3", "py")):
        pytest.skip("Python liegt neben sh/git, PATH laesst sich nicht ausduennen")
    repo = _repo(tmp_path / "repo")
    _with_script(repo)
    bindir = _fake_bin(tmp_path, "python", 'echo "Python wurde nicht gefunden" >&2; exit 9009')
    proc = _hook(repo, "Fix: Größe\n", path=_narrow_path(bindir))
    assert proc.returncode == 0
    assert b"kein Python" in proc.stderr


@pytest.mark.skipif(_SH is None, reason="kein sh")
def test_hook_falls_through_to_next_working_python(tmp_path):
    if any(shutil.which(c, path=_narrow_path()) for c in ("python", "python3", "py")):
        pytest.skip("Python liegt neben sh/git, PATH laesst sich nicht ausduennen")
    repo = _repo(tmp_path / "repo")
    _with_script(repo)
    real = Path(sys.executable).as_posix()
    _fake_bin(tmp_path, "python", "exit 9009")
    bindir = _fake_bin(tmp_path, "py", f'exec "{real}" "$@"')
    assert _hook(repo, "Fix: Größe\n", path=_narrow_path(bindir)).returncode == 1
    assert _hook(repo, "Fix: Groesse\n", path=_narrow_path(bindir)).returncode == 0


@pytest.mark.skipif(_SH is None, reason="kein sh")
def test_hooks_end_to_end_amend_vs_new_commit(tmp_path):
    """Echte Commits mit beiden Hooks: --amend eines Merges geht durch, ein
    neuer Commit mit derselben Umlaut-Zeile nicht."""
    repo = _repo(tmp_path)
    _with_script(repo)
    hooks = repo / ".githooks"
    hooks.mkdir()
    for name in ("commit-msg", "prepare-commit-msg"):
        shutil.copy(_ROOT / ".githooks" / name, hooks / name)
    _merge(repo, "Merge: Zweig für Ö")
    env = {**os.environ,
           "PATH": os.pathsep.join([os.path.dirname(sys.executable), os.environ["PATH"]])}

    def commit(*args):
        return subprocess.run(
            ["git", "-c", "user.name=t", "-c", "user.email=t@example.com",
             "-c", "core.hooksPath=.githooks", "-c", "commit.gpgsign=false",
             "commit", "--allow-empty", *args],
            cwd=repo, capture_output=True, env=env)

    assert commit("--amend", "--no-edit").returncode == 0
    assert commit("-m", "Merge: Zweig für Ö").returncode == 1
