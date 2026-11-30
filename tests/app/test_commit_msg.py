"""Tests fuer tools/check_commit_msg.py (Hook commit-msg und CI). GUI-frei."""
import importlib.util
import subprocess
from pathlib import Path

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


def _git(repo, *args):
    subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@example.com",
                    "-c", "core.hooksPath=", "-c", "commit.gpgsign=false", *args],
                   cwd=repo, check=True, capture_output=True)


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
    assert [line.strip() for _sha, line in found] == ["Schlecht: Ü", "Überschrift"]
    # Commits vor dem Stichtag bleiben unbeanstandet.
    assert check.check_range("basis..HEAD", since=2**62, cwd=tmp_path) == []
