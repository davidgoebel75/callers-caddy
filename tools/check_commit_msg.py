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


def bad_lines(message):
    """Zeilen der Message, die gegen die Regel verstossen."""
    bad = []
    for line in message.split("\n"):
        if line.startswith("#"):
            # "# ---- >8 ----" (git commit -v): darunter steht nur noch der Diff.
            if ">8" in line:
                break
            continue
        if not line.isascii() and not line.lower().startswith(_TRAILERS):
            bad.append(line.rstrip("\r"))
    return bad


def check_range(rev_range, since=SINCE, cwd=None):
    """[(kurz-hash, zeile)] aller Verstoesse im Bereich, ohne Merge-Commits."""
    out = subprocess.run(
        ["git", "log", "--no-merges", "--encoding=UTF-8",
         "--format=%h%x01%ct%x01%B%x00", rev_range],
        cwd=cwd, capture_output=True, check=True).stdout.decode("utf-8", "replace")
    found = []
    for record in filter(str.strip, out.split("\0")):
        sha, stamp, message = record.lstrip("\n").split("\x01", 2)
        if int(stamp) >= since:
            # "#"-Zeilen sind in fertigen Commits Text, keine Kommentare.
            message = message.replace("#", " ")
            found += [(sha, line) for line in bad_lines(message)]
    return found


def main(argv):
    if len(argv) == 2 and argv[0] == "--range":
        found = check_range(argv[1])
    elif len(argv) == 1:
        message = Path(argv[0]).read_text(encoding="utf-8", errors="replace")
        found = [("neu", line) for line in bad_lines(message)]
    else:
        print(__doc__)
        return 2
    if not found:
        return 0
    print("Commit-Message enthaelt Zeichen ausserhalb von ASCII (ae, oe, ue, ss schreiben):")
    for sha, line in found:
        print(f"  {sha}: {line.encode('ascii', 'backslashreplace').decode()}")
    return 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
