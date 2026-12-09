"""Massentest fuer Dialoge am echten Hauptfenster (intern#303, intern#304).

Faehrt wie run_benchmark.py das ECHTE Hauptfenster in einer Sandbox hoch
(Kopie von DB + INI, Plattform windows) und oeffnet Dialoge viele Male
hintereinander. Gesucht sind Fehler, die erst nach vielen Oeffnungen oder bei
schnellem Schliessen auftreten: harte Abstuerze (Access Violation), Python-
Ausnahmen wie "Internal C++ object ... already deleted", Qt-Meldungen wie
"QThread: Destroyed while thread is still running" und Haenger.

Drei Faelle:
  editor   Sequenz-Editor: oeffnen, Tag setzen, speichern, Info-Box schliessen,
           Editor schliessen, danach Tag-Filter an/aus (Ablauf aus intern#303).
  dialogs  Dialoge aus main.py ueber ihre echten Handler, reihum geschlossen:
           sofort (~50 ms), nach ~500 ms abbrechen, nach ~500 ms OK (wo
           harmlos). Diagnose-Center einmal mit laufendem Test F.
  widgets  wie dialogs, aber Dialoge aus den Widgets (Abendplaner, Playlist,
           Rules, Songdaten, Filterleisten); Songdaten mit dem ersten Song.

Ein Absturz beendet den Prozess. Deshalb startet --runs N das Skript N-mal
als eigenen Prozess und fasst die Ergebnisse zusammen.

Aufruf (mit demselben Python wie der Dev-Start, siehe run-cc-dev.bat):
    python tools/benchmark/massentest.py editor  --db "<2_Test>\\callers_caddy.db" --runs 5 --rounds 15
    python tools/benchmark/massentest.py dialogs --db "<2_Test>\\callers_caddy.db" --runs 3 --rounds 10
    python tools/benchmark/massentest.py widgets --db "<2_Test>\\callers_caddy.db" --runs 3 --rounds 9

Gegenprobe gegen einen anderen Code-Stand: Worktree des Stands anlegen und
--repo auf ihn zeigen lassen (das Skript selbst kann aus diesem Stand laufen).

Doku: README.md, Abschnitt "Massentest Dialoge".
"""

from __future__ import annotations

import argparse
import gc
import os
import re
import subprocess
import sys
import time
import traceback
from pathlib import Path

BENCH_DIR = Path(__file__).resolve().parent
REPO_ROOT = BENCH_DIR.parents[1]

ERRORS: list[str] = []
CURRENT = {"case": "start", "round": 0, "mode": ""}


# --- Serie: N Laeufe als eigene Prozesse -------------------------------------

def run_series(args) -> int:
    log_dir = Path(args.log_dir) if args.log_dir else BENCH_DIR / "results" / "massentest"
    log_dir.mkdir(parents=True, exist_ok=True)
    stamp = time.strftime("%Y%m%d_%H%M%S")

    # Offscreen trat der Absturz aus intern#303 nicht auf: Kindprozesse laufen
    # immer mit der echten Plattform.
    env = dict(os.environ)
    if env.pop("QT_QPA_PLATFORM", None):
        print(f"Hinweis: QT_QPA_PLATFORM={os.environ['QT_QPA_PLATFORM']} wird fuer "
              "die Laeufe entfernt, sie laufen mit der echten Plattform.", flush=True)
    # Log ist eine Datei: ohne das schreibt Python cp1252, und ein Pfeil
    # (U+2192) in einem print der App bricht den Lauf ab (Playlist Auto-Fill).
    env["PYTHONIOENCODING"] = "utf-8"

    aborted, with_errors = 0, 0
    for run in range(1, args.runs + 1):
        log = log_dir / f"{stamp}_{args.case}_{run}.txt"
        cmd = [sys.executable, "-X", "faulthandler", __file__, args.case,
               "--db", args.db, "--rounds", str(args.rounds),
               "--repo", str(args.repo), "--single"]
        print(f"Lauf {run}/{args.runs} ... ", end="", flush=True)
        with open(log, "w", encoding="utf-8", errors="replace") as f:
            try:
                rc = subprocess.run(cmd, stdout=f, stderr=subprocess.STDOUT,
                                    timeout=args.timeout, env=env).returncode
            except subprocess.TimeoutExpired:
                rc = "Timeout"
        text = log.read_text(encoding="utf-8", errors="replace")
        rounds_seen = re.findall(r"^>> (.+)$", text, re.M)
        n_errors = len(re.findall(r"^!!! ", text, re.M))
        finished = "ALLE RUNDEN DURCH" in text
        if not finished:
            aborted += 1
        elif n_errors:
            with_errors += 1
        # Nach "ALLE RUNDEN DURCH" endet der Prozess per os._exit; Windows
        # meldet dabei oft 0xC0000005 aus dem Abbau. Das zaehlt nicht.
        rc_text = f"{rc}"
        if finished and isinstance(rc, int) and rc != 0:
            rc_text += " (Abbau, zaehlt nicht)"
        line = (f"Lauf {run}: exit {rc_text}, "
                f"{'durch' if finished else 'ABBRUCH'}, Fehler {n_errors}, "
                f"zuletzt: {rounds_seen[-1] if rounds_seen else '-'}")
        print(line, flush=True)
        for err in re.findall(r"^!!! (.+)$", text, re.M)[:5]:
            print(f"    {err[:160]}", flush=True)
    print(f"\nErgebnis {args.case}: {aborted} von {args.runs} Laeufen "
          f"abgebrochen, {with_errors} mit Fehlern. Logs: {log_dir}")
    return 1 if (aborted or with_errors) else 0


# --- Einzellauf (in-process) -------------------------------------------------

def _report(kind, text):
    entry = (f"{kind} [{CURRENT['case']} R{CURRENT['round']} "
             f"{CURRENT['mode']}]: {text}")
    ERRORS.append(entry)
    print("!!! " + entry.replace("\n", " | "), flush=True)


def _excepthook(typ, value, tb):
    _report("AUSNAHME", "".join(traceback.format_exception(typ, value, tb)).strip())


def _start_app(args):
    # run_benchmark aus DIESEM Ordner, App-Code aus --repo (Gegenprobe)
    sys.path.insert(0, str(BENCH_DIR))
    import run_benchmark as rb
    rb.SRC_DIR = Path(args.repo) / "src"
    rb.SANDBOX_DIR = BENCH_DIR / ".sandbox"
    sandbox = rb.prepare_sandbox(args.db, None, False)
    app, win, _ = rb.boot(sandbox, False)
    # Der Modal-Waechter des Benchmarks schloesse den Ziel-Dialog selbst
    win._bench_modal_guard.stop()
    # Die Lokations-Rueckfrage beim Start kaeme, bevor der eigene Waechter
    # laeuft, und blockierte den Lauf je nach Wochentag und Uhrzeit.
    win._auto_detect_location_on_startup = lambda: None

    # Hook erst NACH boot(): import main ruft crash_handler.setup(), das
    # sys.excepthook ueberschreibt. Der vorhandene Hook wird weitergereicht,
    # damit das Crash-Log nichts verliert.
    previous_hook = sys.excepthook

    def _chained_hook(typ, value, tb):
        _excepthook(typ, value, tb)
        previous_hook(typ, value, tb)
    sys.excepthook = _chained_hook

    from PySide6.QtCore import qInstallMessageHandler
    from PySide6.QtWidgets import QFileDialog

    previous_handler = None

    def _qt_msg(mode, ctx, msg):
        if any(s in msg for s in ("deleted", "Destroyed", "destroyed while")):
            _report("QT", msg)
        else:
            print(f"[Qt] {msg}", flush=True)     # Log fuer die Diagnose vollstaendig
        if callable(previous_handler):
            previous_handler(mode, ctx, msg)
    previous_handler = qInstallMessageHandler(_qt_msg)

    # Keine nativen Datei-Dialoge (blockieren unbeaufsichtigt), kein Explorer
    QFileDialog.getOpenFileNames = staticmethod(lambda *a, **k: ([], ""))
    QFileDialog.getOpenFileName = staticmethod(lambda *a, **k: ("", ""))
    QFileDialog.getExistingDirectory = staticmethod(lambda *a, **k: "")
    QFileDialog.getSaveFileName = staticmethod(lambda *a, **k: ("", ""))
    os.startfile = lambda *a, **k: None
    return app, win


def _pump(ms):
    from PySide6.QtWidgets import QApplication
    end = time.perf_counter() + ms / 1000
    while time.perf_counter() < end:
        QApplication.processEvents()
        time.sleep(0.005)


def _modal_guard(app, win, is_target):
    """Schliesst alles Modale, was nicht der Ziel-Dialog ist (Info-Boxen,
    Rueckfragen, Folge-Meldungen)."""
    from PySide6.QtCore import QTimer

    def _close_other():
        w = app.activeModalWidget()
        if w is not None and w is not win and not is_target(w):
            w.close()
    t = QTimer()
    t.setInterval(100)
    t.timeout.connect(_close_other)
    t.start()
    return t


def case_editor(app, win, rounds):
    from PySide6.QtCore import QTimer

    def is_editor(w):
        return w is not None and any(
            c.__name__ == "SequenceEditorDialog" for c in type(w).__mro__)

    sw = win.sequences_widget
    seq_id = (sw.get_filtered_seq_ids() or [None])[0]
    print(f"Sequenz {seq_id}", flush=True)
    win._massentest_guard = _modal_guard(app, win, is_editor)  # Referenz halten

    def in_editor(start):
        dlg = app.activeModalWidget()
        if not is_editor(dlg):
            if time.perf_counter() - start > 8:
                _report("HAENGER", "Editor nicht erschienen")
                return
            QTimer.singleShot(50, lambda: in_editor(start))
            return
        _pump(200)
        dlg._combo_tags.setCurrentText("Massentest")
        dlg._on_save()              # blockiert, bis der Waechter die Info-Box schliesst
        _pump(200)
        dlg.reject()

    for rnd in range(1, rounds + 1):
        CURRENT.update(case="Sequenz-Editor", round=rnd, mode="speichern")
        print(f">> Sequenz-Editor R{rnd}", flush=True)
        QTimer.singleShot(300, lambda s=time.perf_counter(): in_editor(s))
        win._on_sequence_editor(seq_id)
        _pump(300)
        sw.rule_set_tags("Massentest")
        _pump(300)
        sw.rule_set_tags("")
        _pump(300)


def case_dialogs(app, win, rounds, which="dialogs"):
    from PySide6.QtCore import QTimer
    from PySide6.QtWidgets import QDialog

    target = {"dlg": None}
    win._massentest_guard = _modal_guard(
        app, win, lambda w: target["dlg"] is None or w is target["dlg"])

    def driver(mode, ok_allowed, extra, start):
        w = app.activeModalWidget()
        if w is None or w is win:
            if time.perf_counter() - start > 8:
                _report("HAENGER", "Dialog nicht erschienen")
                target["dlg"] = False
                return
            QTimer.singleShot(20, lambda: driver(mode, ok_allowed, extra, start))
            return
        target["dlg"] = w
        if CURRENT["round"] == 1:
            print(f"   offen: {type(w).__name__}", flush=True)
        if extra:
            extra(w)

        def close_target():
            try:
                if mode == "ok" and ok_allowed and isinstance(w, QDialog):
                    w.accept()
                else:
                    w.reject()
            except RuntimeError as e:
                _report("AUSNAHME", f"beim Schliessen: {e}")
        QTimer.singleShot(50 if mode == "sofort" else 500, close_target)

    def start_test_f(dlg):
        from diagnose_center import ExternalLoadTest
        tests = dlg.findChildren(ExternalLoadTest)
        if tests:
            tests[0]._on_start_clicked()

    if which == "widgets":
        cases = _widget_cases(win)
    else:
        # (Name, Aufruf, OK erlaubt, Zusatz im offenen Dialog)
        # Diagnose-Center mit Test F zuletzt: ein Abbruch dort verdeckt sonst den Rest.
        cases = [
            ("Neuer Song (Quelle)", win._on_new_song, False, None),
            ("Lokation", win._on_location_button_clicked, True, None),
            ("Programmwahl", win._pick_session_programs, True, None),
            ("Programmwahl Einstellungen", lambda: win._settings_pick_programs([]), True, None),
            ("To-Call", win._open_tocall_fill, False, None),
            ("Genre-Manager", win._manage_genres, True, None),
            ("Tanzprogramm-Manager", win._manage_dance_programs, True, None),
            ("Duplikate", win._on_deduplication, True, None),
            ("Call-Mapping", win._open_call_mapping, False, None),
            ("Musikordner", win._manage_music_dirs, True, None),
            ("Einstellungen", win._show_settings_dialog, True, None),
            ("Diagnose-Center", win._open_diagnose_center, True, None),
            ("Diagnose-Center Test F", win._open_diagnose_center, True, start_test_f),
        ]
    modes = ("sofort", "abbrechen", "ok")
    for name, call, ok_allowed, extra in cases:
        for rnd in range(1, rounds + 1):
            mode = modes[(rnd - 1) % 3]
            CURRENT.update(case=name, round=rnd, mode=mode)
            print(f">> {name} R{rnd} {mode}", flush=True)
            target["dlg"] = None
            QTimer.singleShot(0, lambda m=mode, o=ok_allowed, e=extra,
                              s=time.perf_counter(): driver(m, o, e, s))
            try:
                call()
            except Exception:
                _excepthook(*sys.exc_info())
            target["dlg"] = False
            _pump(400)                  # deleteLater und Rest-Timer laufen lassen
            gc.collect()
            _pump(100)


def _widget_cases(win):
    """Dialoge aus den Widgets (intern#304 Teil 2), ueber ihre echten Handler.
    Die Songdaten-Dialoge brauchen einen geladenen Song: der erste der DB."""
    from PySide6.QtWidgets import QWidget

    def find(clsname):
        hits = [w for w in win.findChildren(QWidget) if type(w).__name__ == clsname]
        if not hits:
            _report("SETUP", f"{clsname} nicht gefunden")
        return hits

    sd = win.song_data
    row = win.db._conn.execute("SELECT id FROM songs ORDER BY id LIMIT 1").fetchone()
    if row:
        sd.load_song(win.db.get_by_id(row[0]))
    else:
        _report("SETUP", "keine Songs in der DB, Songdaten-Faelle laufen leer")
    cases = []
    for ep in find("EveningPlannerWidget")[:1]:
        cases += [("Abendplaner Regeln", ep._show_rules, True, None),
                  ("Abendplaner Pause", ep._add_pause, True, None),
                  ("Abendplaner Genre-Filter", ep._open_genre_dialog, True, None)]
    for pl in find("PlaylistManagerWidget")[:1]:
        cases.append(("Playlist Auto-Fill", pl._on_auto_fill, True, None))
    for rw in find("RulesWidget")[:1]:
        # OK ohne gedrueckte Taste legt nichts an; Abbrechen reicht hier
        cases.append(("Rules Tasten-Trigger", rw._on_create_key_trigger, False, None))
    cases += [("Songdaten Genres", sd._edit_genres, True, None),
              ("Songdaten Eigenschaften", sd._on_extended_data, True, None)]
    cases += [(f"Filterleiste {i + 1}", bar._open_custom_filter_dialog, True, None)
              for i, bar in enumerate(find("SongFilterBar"))]
    return cases


def run_single(args) -> None:
    app, win = _start_app(args)
    _pump(3000)                         # Sequenzen deferred laden lassen
    if args.case == "editor":
        case_editor(app, win, args.rounds)
    else:
        case_dialogs(app, win, args.rounds, args.case)
    print(f"ALLE RUNDEN DURCH, Fehler: {len(ERRORS)}", flush=True)
    sys.stdout.flush()
    os._exit(0)                         # Abbau der App nicht mitmessen


def main():
    p = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    p.add_argument("case", choices=("editor", "dialogs", "widgets"))
    p.add_argument("--db", required=True, help="DB der Testumgebung (wird in die Sandbox kopiert)")
    p.add_argument("--rounds", type=int, default=10, help="Runden je Dialog und Lauf")
    p.add_argument("--runs", type=int, default=3, help="Laeufe als eigene Prozesse")
    p.add_argument("--repo", default=str(REPO_ROOT),
                   help="Code-Stand, dessen src/ getestet wird (Default: dieser Klon)")
    p.add_argument("--timeout", type=int, default=900, help="Sekunden je Lauf")
    p.add_argument("--log-dir", default="", help="Default: results/massentest/")
    p.add_argument("--single", action="store_true", help=argparse.SUPPRESS)
    args = p.parse_args()
    # Absolut machen: boot() wechselt vor dem Import in die Sandbox, ein
    # relativer Pfad endete sonst als ModuleNotFoundError (= scheinbarer Absturz).
    args.repo = Path(args.repo).resolve()
    if not (args.repo / "src" / "main.py").is_file():
        p.error(f"--repo {args.repo}: src/main.py nicht gefunden")
    if args.single:
        run_single(args)
    else:
        sys.exit(run_series(args))


if __name__ == "__main__":
    main()
