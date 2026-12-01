"""Commit-Messages muessen ASCII sein (CODING_STANDARDS.md).

  python tools/check_commit_msg.py <message-datei>          (Hook commit-msg)
  python tools/check_commit_msg.py --range <basis>..<kopf>  (CI)

Ausgenommen sind Merge-Commits (GitHub uebernimmt den PR-Titel) und Trailer mit
Personennamen. Die Ausgabe selbst bleibt ASCII, damit sie in jeder Konsole lesbar ist.
"""
import datetime
import subprocess
import sys
from pathlib import Path

_TRAILERS = ("co-authored-by:", "signed-off-by:")
# Aeltere Commits werden nicht rueckwirkend geprueft.
SINCE = datetime.datetime(2026, 11, 30, tzinfo=datetime.timezone.utc).timestamp()


def bad_lines(message, comments=True):
    """Zeilen der Message, die gegen die Regel verstossen. comments=True: wie im
    Hook, "#"-Zeilen sind gits Kommentare. In fertigen Commits sind sie Text."""
    bad = []
    for line in message.split("\n"):
        if comments and line.startswith("#"):
            # "# ---- >8 ----" (git commit -v): darunter steht nur noch der Diff.
            if ">8" in line:
                break
            continue
        if not line.isascii() and not line.lower().startswith(_TRAILERS):
            bad.append(line.rstrip("\r"))
    return bad


def check_range(rev_range, since=SINCE, cwd=None):
    """[(kurz-hash, zeile)] aller Verstoesse im Bereich, ohne Merge-Commits.

    Stichtag nach dem Autor-Datum (%at): Ein Rebase erneuert nur das
    Committer-Datum, aeltere Commits bleiben damit ausgenommen (intern#289).
    Scheitert git, steht gits Meldung im RuntimeError."""
    proc = subprocess.run(
        ["git", "log", "--no-merges", "--encoding=UTF-8",
         "--format=%h%x01%at%x01%B%x00", rev_range],
        cwd=cwd, capture_output=True)
    if proc.returncode:
        raise RuntimeError(proc.stderr.decode("utf-8", "replace").strip()
                           or f"git log {rev_range}: Exit-Code {proc.returncode}")
    out = proc.stdout.decode("utf-8", "replace")
    found = []
    for record in filter(str.strip, out.split("\0")):
        sha, stamp, message = record.lstrip("\n").split("\x01", 2)
        if int(stamp) >= since:
            # "#"-Zeilen sind in fertigen Commits Text, keine Kommentare.
            found += [(sha, line) for line in bad_lines(message, comments=False)]
    return found


REUSED_MARKER = "CC_REUSED_MESSAGE"


def merge_head_lines(cwd=None):
    """Zeilen der Message von HEAD, wenn dieser Commit sie uebernimmt und HEAD
    ein Merge-Commit ist, sonst leer.

    Fuer --amend eines Merge-Commits: Dann gibt es kein MERGE_HEAD mehr, die
    uebernommenen Zeilen des Merges bleiben aber ausgenommen (intern#289). Ob
    der Commit die Message von HEAD uebernimmt, merkt sich der Hook
    prepare-commit-msg in der Datei REUSED_MARKER (mit der ID von HEAD). Ohne
    sie, also bei einem normalen Commit auf einen Merge, wird jede Zeile
    geprueft, auch eine wortgleich uebernommene (Review zu #215)."""
    def git(*args):
        proc = subprocess.run(["git", *args], cwd=cwd, capture_output=True)
        return proc.stdout.decode("utf-8", "replace") if proc.returncode == 0 else ""

    marker = git("rev-parse", "--git-path", REUSED_MARKER).strip()
    if not marker:
        return set()
    marker = Path(cwd or ".") / marker
    try:
        reused = marker.read_text(encoding="ascii").strip()
    except (OSError, UnicodeDecodeError):
        return set()
    parents = git("rev-list", "--parents", "-n", "1", "HEAD").split()
    if len(parents) < 3 or parents[0] != reused:
        return set()
    # --encoding: gits Ausgabe-Kodierung haengt sonst an i18n.logOutputEncoding
    message = git("log", "-1", "--encoding=UTF-8", "--format=%B", "HEAD")
    return {line.rstrip("\r") for line in message.split("\n")}


def _ascii(text):
    return text.encode("ascii", "backslashreplace").decode()


def main(argv):
    if len(argv) == 2 and argv[0] == "--range":
        try:
            found = check_range(argv[1])
        except RuntimeError as exc:
            print(f"git log fehlgeschlagen: {_ascii(str(exc))}")
            return 2
    elif len(argv) == 1:
        message = Path(argv[0]).read_text(encoding="utf-8", errors="replace")
        from_merge = merge_head_lines()
        found = [("neu", line) for line in bad_lines(message) if line not in from_merge]
    else:
        print(__doc__)
        return 2
    if not found:
        return 0
    print("Commit-Message enthaelt Zeichen ausserhalb von ASCII (ae, oe, ue, ss schreiben):")
    for sha, line in found:
        print(f"  {sha}: {_ascii(line)}")
    return 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
