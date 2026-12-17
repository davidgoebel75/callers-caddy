#!/usr/bin/env python3
"""Song-Katalog ins Repo schieben: Quell-CSV pruefen, kopieren, PR oeffnen.

Quelle ist eine externe Quelldatei (CSV, Pfad per --source).
Deren Update ruft dieses Skript nach jedem Lauf auf (intern#126); man kann es
aber auch von Hand starten.

Ablauf, wenn sich der Katalog geaendert hat:
  1. CSV pruefen: Spalten wie song_catalog.COLUMNS, nicht leer, jede Zeile mit
     Song Title und Label Code, nicht drastisch geschrumpft (Schutz vor einer
     kaputten Lieferung, intern#319).
  2. Ist schon ein Katalog-PR (Branch chore/song-catalog-*) offen: bei gleichem
     Inhalt nichts tun, sonst dessen Branch aktualisieren - nie ein zweiter PR.
     Sonst Branch chore/song-catalog-JJJJ-MM-TT von origin/develop anlegen.
  3. music-extended-data/music_extended_data.csv ersetzen, committen, pushen.
  4. Pull Request nach develop oeffnen bzw. Titel/Text des offenen PRs
     aktualisieren (gh). Gemergt wird von Hand.
  5. Zurueck auf den vorherigen Branch.

Nie direkt auf develop/main. Bricht ab, wenn das Repo getrackte, nicht
committete Aenderungen hat (ungetrackte Dateien stoeren nicht).

Aufrufe:
    python tools/update_song_catalog.py --source <pfad/katalog.csv>
    python tools/update_song_catalog.py --source <pfad> --dry-run      # nur pruefen + Diff zeigen
    python tools/update_song_catalog.py --source <pfad> --no-pr        # Branch + Commit, kein Push/PR

Exit-Codes: 0 = ok/unveraendert, 1 = Pruefung fehlgeschlagen, 2 = Git/gh-Fehler.
"""
from __future__ import annotations

import argparse
import csv
import datetime as dt
import io
import json
import subprocess
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
TARGET = REPO_ROOT / "music-extended-data" / "music_extended_data.csv"
BASE_BRANCH = "develop"
BRANCH_PREFIX = "chore/song-catalog-"

sys.path.insert(0, str(REPO_ROOT / "src"))
from song_catalog import COLUMNS  # noqa: E402  (Spalten an einer Stelle)

# Neuer Katalog darf hoechstens so stark schrumpfen (sonst kaputte Lieferung).
MIN_KEEP_RATIO = 0.95
# So viele neue/entfallene Songs werden im PR namentlich gelistet.
MAX_LISTED = 60


def _read(path: Path) -> tuple:
    with open(path, newline="", encoding="utf-8") as f:
        reader = csv.DictReader(f)
        header = list(reader.fieldnames or [])
        rows = list(reader)
    return header, rows


def _key(row: dict) -> tuple:
    return (row.get("Song Title", "").strip(), row.get("Label Code", "").strip(),
            row.get("Number", "").strip())


def _fmt(key: tuple) -> str:
    title, code, num = key
    label = " ".join(x for x in (code, num) if x)
    return f"{title} ({label})" if label else title


def validate(source: Path) -> tuple:
    """(neue Zeilen, Fehlertext oder '')."""
    if not source.is_file():
        return [], f"Quelle nicht gefunden: {source}"
    header, rows = _read(source)
    if header != COLUMNS:
        return [], f"Unerwartete Spalten: {header} (erwartet {COLUMNS})"
    if not rows:
        return [], "Quelle ist leer"
    # Zeilen pruefen, nicht nur die Kopfzeile: ein Scraper mit verschobenen
    # Spalten liefert sonst Songs ohne Titel (intern#319). Nummer darf fehlen.
    bad = [(i, r) for i, r in enumerate(rows, start=2)
           if not (r.get("Song Title") or "").strip() or not (r.get("Label Code") or "").strip()]
    if bad:
        # Rohwerte der Zeile zeigen: bei verschobenen Spalten sagen die
        # Feldnamen nichts mehr
        examples = "; ".join(f"Zeile {i}: " + _short(",".join(r.get(c) or "" for c in COLUMNS))
                             for i, r in bad[:5])
        return [], (f"{len(bad)} Zeile(n) ohne Song Title oder Label Code "
                    f"(z. B. {examples}) - Quelle pruefen, nichts uebernommen")
    if TARGET.is_file():
        _h, old = _read(TARGET)
        if old and len(rows) < len(old) * MIN_KEEP_RATIO:
            return [], (f"Katalog geschrumpft: {len(rows)} statt {len(old)} Zeilen "
                        f"(< {MIN_KEEP_RATIO:.0%}) - Quelle pruefen, nichts uebernommen")
    return rows, ""


def diff(new_rows: list) -> tuple:
    old_keys = set()
    if TARGET.is_file():
        old_keys = {_key(r) for r in _read(TARGET)[1]}
    new_keys = {_key(r) for r in new_rows}
    return sorted(new_keys - old_keys), sorted(old_keys - new_keys)


def _git(*args, check=True) -> str:
    res = subprocess.run(["git", *args], cwd=REPO_ROOT, capture_output=True,
                         text=True, encoding="utf-8")
    if check and res.returncode != 0:
        raise RuntimeError(f"git {' '.join(args)}: {res.stderr.strip() or res.stdout.strip()}")
    return res.stdout.strip()


def _short(text: str, n: int = 60) -> str:
    return text if len(text) <= n else text[:n - 1] + "…"


def _gh(*args) -> subprocess.CompletedProcess:
    return subprocess.run(["gh", *args], cwd=REPO_ROOT, capture_output=True,
                          text=True, encoding="utf-8")


def pick_catalog_pr(prs: list) -> dict | None:
    """Aeltesten offenen Katalog-PR aus 'gh pr list --json' waehlen (oder None)."""
    cands = [p for p in prs if str(p.get("headRefName", "")).startswith(BRANCH_PREFIX)]
    return min(cands, key=lambda p: p["number"]) if cands else None


def _open_catalog_pr() -> dict | None:
    res = _gh("pr", "list", "--base", BASE_BRANCH, "--state", "open", "--limit", "100",
              "--json", "number,headRefName,url")
    if res.returncode != 0:
        # Ohne diese Auskunft lieber abbrechen als einen Doppel-PR riskieren
        raise RuntimeError(f"gh pr list: {res.stderr.strip() or res.stdout.strip()}")
    return pick_catalog_pr(json.loads(res.stdout or "[]"))


def _rows_on_branch(branch: str) -> list:
    rel = TARGET.relative_to(REPO_ROOT).as_posix()
    text = _git("show", f"origin/{branch}:{rel}")
    return list(csv.DictReader(io.StringIO(text)))


def _branch_name() -> str:
    base = f"{BRANCH_PREFIX}{dt.date.today().isoformat()}"
    existing = set(_git("branch", "--all", "--format=%(refname:short)").split())
    name, n = base, 2
    while name in existing or f"origin/{name}" in existing:
        name, n = f"{base}-{n}", n + 1
    return name


def _pr_body(added: list, removed: list, total: int) -> str:
    lines = [f"Automatische Aktualisierung des Song-Katalogs (intern#126), "
             f"{total} Songs: **+{len(added)}** neu, **-{len(removed)}** entfallen.", ""]
    for title, keys in (("Neu", added), ("Entfallen", removed)):
        if keys:
            lines.append(f"### {title}")
            lines += [f"- {_fmt(k)}" for k in keys[:MAX_LISTED]]
            if len(keys) > MAX_LISTED:
                lines.append(f"- … und {len(keys) - MAX_LISTED} weitere")
            lines.append("")
    lines.append("Erzeugt von `tools/update_song_catalog.py` "
                 "(aufgerufen vom Update der Quelldatei).")
    return "\n".join(lines)


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--source", type=Path, required=True)
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--no-pr", action="store_true")
    args = ap.parse_args()

    rows, err = validate(args.source)
    if err:
        print(f"[Katalog] FEHLER: {err}")
        return 1
    # Inhalt vergleichen, nicht Bytes: die Quelle schreibt CRLF, das Repo LF
    if TARGET.is_file() and _read(TARGET)[1] == rows:
        print(f"[Katalog] Unveraendert ({len(rows)} Songs) - nichts zu tun.")
        return 0
    added, removed = diff(rows)
    summary = f"+{len(added)}/-{len(removed)}, {len(rows)} Songs"
    print(f"[Katalog] Aenderung: {summary}")
    for k in added[:10]:
        print(f"  + {_fmt(k)}")
    if args.dry_run:
        return 0

    try:
        if _git("status", "--porcelain", "--untracked-files=no"):
            print("[Katalog] ABBRUCH: CC-Repo hat nicht committete Aenderungen "
                  f"({REPO_ROOT}). Erst committen/stashen, dann erneut starten.")
            return 2
        start = _git("rev-parse", "--abbrev-ref", "HEAD")
        if start == "HEAD":
            print("[Katalog] ABBRUCH: detached HEAD. Erst einen Branch auschecken.")
            return 2
        _git("fetch", "origin", BASE_BRANCH)
        # Schon ein Katalog-PR offen? Dann keinen zweiten anlegen (intern#319):
        # gleicher Inhalt -> nichts tun, anderer Inhalt -> dessen Branch aktualisieren.
        open_pr = _open_catalog_pr()
        if open_pr:
            branch = open_pr["headRefName"]
            _git("fetch", "origin", branch)
            if _rows_on_branch(branch) == rows:
                print(f"[Katalog] Schon offen in PR #{open_pr['number']} ({open_pr['url']}) "
                      "- nichts zu tun, erst mergen.")
                return 0
            _git("switch", "-C", branch, "--no-track", f"origin/{branch}")
        else:
            branch = _branch_name()
            # --no-track: sonst waere origin/develop der Upstream (intern#121)
            _git("switch", "-c", branch, "--no-track", f"origin/{BASE_BRANCH}")
        try:
            # Mit LF schreiben (.gitattributes: eol=lf), sonst meldet der
            # naechste Lauf / git status eine Scheinaenderung
            TARGET.write_bytes(args.source.read_bytes().replace(b"\r\n", b"\n"))
            _git("add", str(TARGET.relative_to(REPO_ROOT)))
            _git("commit", "-m", f"Chore(Katalog): Song-Katalog aktualisiert ({summary})",
                 "-m", "Automatisch per tools/update_song_catalog.py (intern#126).")
            if args.no_pr:
                print(f"[Katalog] Commit auf {branch} (ohne Push/PR).")
                return 0
            title = f"Song-Katalog aktualisiert ({summary})"
            body = _pr_body(added, removed, len(rows))
            if open_pr:
                _git("push", "origin", branch)
                # Titel/Text auf den neuen Stand bringen (Zaehler im Titel)
                res = _gh("pr", "edit", str(open_pr["number"]), "--title", title, "--body", body)
                if res.returncode != 0:
                    print(f"[Katalog] Push ok, PR-Text nicht aktualisiert: {res.stderr.strip()}")
                    return 2
                print(f"[Katalog] Offenen PR #{open_pr['number']} aktualisiert: {open_pr['url']}")
                return 0
            _git("push", "-u", "origin", branch)
            res = _gh("pr", "create", "--base", BASE_BRANCH, "--head", branch,
                      "--title", title, "--body", body)
            if res.returncode != 0:
                print(f"[Katalog] Push ok, PR fehlgeschlagen: {res.stderr.strip()}")
                return 2
            print(f"[Katalog] PR: {res.stdout.strip()}")
        except RuntimeError:
            # Geschriebene CSV nicht im Arbeitsbaum liegen lassen
            _git("checkout", "HEAD", "--", str(TARGET.relative_to(REPO_ROOT)), check=False)
            raise
        finally:
            _git("switch", start, check=False)
    except RuntimeError as e:
        print(f"[Katalog] Git-Fehler: {e}")
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
