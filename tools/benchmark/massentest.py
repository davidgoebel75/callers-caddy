"""Massentest fuer Dialoge am echten Hauptfenster (intern#303, intern#304).

Faehrt wie run_benchmark.py das ECHTE Hauptfenster in einer Sandbox hoch
(Kopie von DB + INI, Plattform windows) und oeffnet Dialoge viele Male
hintereinander. Gesucht sind Fehler, die erst nach vielen Oeffnungen oder bei
schnellem Schliessen auftreten: harte Abstuerze (Access Violation), Python-
Ausnahmen wie "Internal C++ object ... already deleted", Qt-Meldungen wie
"QThread: Destroyed while thread is still running" und Haenger.

Zwei Faelle:
  editor   Sequenz-Editor: oeffnen, Tag setzen, speichern, Info-Box schliessen,
           Editor schliessen, danach Tag-Filter an/aus (Ablauf aus intern#303).
  dialoge  Dialoge aus main.py ueber ihre echten Handler, reihum geschlossen:
           sofort (~50 ms), nach ~500 ms abbrechen, nach ~500 ms OK (wo
           harmlos). Diagnose-Center einmal mit laufendem Test F.

Ein Absturz beendet den Prozess. Deshalb startet --laeufe N das Skript N-mal
als eigenen Prozess und fasst die Ergebnisse zusammen.

Aufruf (mit demselben Python wie der Dev-Start, siehe run-cc-dev.bat):
    python tools/benchmark/massentest.py editor  --db "<2_Test>\\callers_caddy.db" --laeufe 5 --runden 15
    python tools/benchmark/massentest.py dialoge --db "<2_Test>\\callers_caddy.db" --laeufe 3 --runden 10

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

FEHLER: list[str] = []
AKTUELL = {"fall": "start", "runde": 0, "modus": ""}


# --- Serie: N Laeufe als eigene Prozesse -------------------------------------

def serie(args) -> int:
    log_dir = Path(args.log_dir) if args.log_dir else BENCH_DIR / "results" / "massentest"
    log_dir.mkdir(parents=True, exist_ok=True)
    stempel = time.strftime("%Y%m%d_%H%M%S")
    zeilen, abstuerze, mit_fehlern = [], 0, 0
    for lauf in range(1, args.laeufe + 1):
        log = log_dir / f"{stempel}_{args.fall}_{lauf}.txt"
        cmd = [sys.executable, "-X", "faulthandler", __file__, args.fall,
               "--db", args.db, "--runden", str(args.runden),
               "--repo", str(args.repo), "--einzeln"]
        print(f"Lauf {lauf}/{args.laeufe} ... ", end="", flush=True)
        with open(log, "w", encoding="utf-8", errors="replace") as f:
            try:
                rc = subprocess.run(cmd, stdout=f, stderr=subprocess.STDOUT,
                                    timeout=args.timeout).returncode
            except subprocess.TimeoutExpired:
                rc = "Timeout"
        text = log.read_text(encoding="utf-8", errors="replace")
        runden = re.findall(r"^>> (.+)$", text, re.M)
        n_fehler = len(re.findall(r"^!!! ", text, re.M))
        durch = "ALLE RUNDEN DURCH" in text
        if not durch:
            abstuerze += 1
        elif n_fehler:
            mit_fehlern += 1
        zeile = (f"Lauf {lauf}: exit {rc}, "
                 f"{'durch' if durch else 'ABBRUCH'}, Fehler {n_fehler}, "
                 f"zuletzt: {runden[-1] if runden else '-'}")
        print(zeile, flush=True)
        for fz in re.findall(r"^!!! (.+)$", text, re.M)[:5]:
            print(f"    {fz[:160]}", flush=True)
        zeilen.append(zeile)
    print(f"\nErgebnis {args.fall}: {abstuerze} von {args.laeufe} Laeufen "
          f"abgebrochen, {mit_fehlern} mit Fehlern. Logs: {log_dir}")
    return 1 if (abstuerze or mit_fehlern) else 0


# --- Einzellauf (in-process) -------------------------------------------------

def _melde(art, text):
    eintrag = (f"{art} [{AKTUELL['fall']} R{AKTUELL['runde']} "
               f"{AKTUELL['modus']}]: {text}")
    FEHLER.append(eintrag)
    print("!!! " + eintrag.replace("\n", " | "), flush=True)


def _excepthook(typ, wert, tb):
    _melde("AUSNAHME", "".join(traceback.format_exception(typ, wert, tb)).strip())


def _starte_app(args):
    sys.excepthook = _excepthook
    # run_benchmark aus DIESEM Ordner, App-Code aus --repo (Gegenprobe)
    sys.path.insert(0, str(BENCH_DIR))
    import run_benchmark as rb
    rb.SRC_DIR = Path(args.repo) / "src"
    rb.SANDBOX_DIR = BENCH_DIR / ".sandbox"
    sandbox = rb.prepare_sandbox(args.db, None, False)
    app, win, _ = rb.boot(sandbox, False)
    # Der Modal-Waechter des Benchmarks schloesse den Ziel-Dialog selbst
    win._bench_modal_guard.stop()

    from PySide6.QtCore import qInstallMessageHandler
    from PySide6.QtWidgets import QFileDialog

    def _qt_msg(_mode, _ctx, msg):
        if any(s in msg for s in ("deleted", "Destroyed", "destroyed while")):
            _melde("QT", msg)
    qInstallMessageHandler(_qt_msg)

    # Keine nativen Datei-Dialoge (blockieren unbeaufsichtigt), kein Explorer
    QFileDialog.getOpenFileNames = staticmethod(lambda *a, **k: ([], ""))
    QFileDialog.getOpenFileName = staticmethod(lambda *a, **k: ("", ""))
    QFileDialog.getExistingDirectory = staticmethod(lambda *a, **k: "")
    QFileDialog.getSaveFileName = staticmethod(lambda *a, **k: ("", ""))
    os.startfile = lambda *a, **k: None
    return app, win


def _pump(ms):
    from PySide6.QtWidgets import QApplication
    ende = time.perf_counter() + ms / 1000
    while time.perf_counter() < ende:
        QApplication.processEvents()
        time.sleep(0.005)


def _waechter(app, win, ist_ziel):
    """Schliesst alles Modale, was nicht der Ziel-Dialog ist (Info-Boxen,
    Rueckfragen, Folge-Meldungen)."""
    from PySide6.QtCore import QTimer

    def _zu():
        w = app.activeModalWidget()
        if w is not None and w is not win and not ist_ziel(w):
            w.close()
    t = QTimer()
    t.setInterval(100)
    t.timeout.connect(_zu)
    t.start()
    return t


def fall_editor(app, win, runden):
    from PySide6.QtCore import QTimer

    def ist_editor(w):
        return w is not None and any(
            c.__name__ == "SequenceEditorDialog" for c in type(w).__mro__)

    sw = win.sequences_widget
    seq_id = (sw.get_filtered_seq_ids() or [None])[0]
    print(f"Sequenz {seq_id}", flush=True)
    win._massentest_waechter = _waechter(app, win, ist_editor)  # Referenz halten

    def im_editor(start):
        dlg = app.activeModalWidget()
        if not ist_editor(dlg):
            if time.perf_counter() - start > 8:
                _melde("HAENGER", "Editor nicht erschienen")
                return
            QTimer.singleShot(50, lambda: im_editor(start))
            return
        _pump(200)
        dlg._combo_tags.setCurrentText("Massentest")
        dlg._on_save()              # blockiert, bis der Waechter die Info-Box schliesst
        _pump(200)
        dlg.reject()

    for runde in range(1, runden + 1):
        AKTUELL.update(fall="Sequenz-Editor", runde=runde, modus="speichern")
        print(f">> Sequenz-Editor R{runde}", flush=True)
        QTimer.singleShot(300, lambda s=time.perf_counter(): im_editor(s))
        win._on_sequence_editor(seq_id)
        _pump(300)
        sw.rule_set_tags("Massentest")
        _pump(300)
        sw.rule_set_tags("")
        _pump(300)


def fall_dialoge(app, win, runden):
    from PySide6.QtCore import QTimer
    from PySide6.QtWidgets import QDialog

    ziel = {"dlg": None}
    win._massentest_waechter = _waechter(
        app, win, lambda w: ziel["dlg"] is None or w is ziel["dlg"])

    def treiber(modus, ok_erlaubt, extra, start):
        w = app.activeModalWidget()
        if w is None or w is win:
            if time.perf_counter() - start > 8:
                _melde("HAENGER", "Dialog nicht erschienen")
                ziel["dlg"] = False
                return
            QTimer.singleShot(20, lambda: treiber(modus, ok_erlaubt, extra, start))
            return
        ziel["dlg"] = w
        if AKTUELL["runde"] == 1:
            print(f"   offen: {type(w).__name__}", flush=True)
        if extra:
            extra(w)

        def zu():
            try:
                if modus == "ok" and ok_erlaubt and isinstance(w, QDialog):
                    w.accept()
                else:
                    w.reject()
            except RuntimeError as e:
                _melde("AUSNAHME", f"beim Schliessen: {e}")
        QTimer.singleShot(50 if modus == "sofort" else 500, zu)

    def test_f_starten(dlg):
        from diagnose_center import ExternalLoadTest
        tests = dlg.findChildren(ExternalLoadTest)
        if tests:
            tests[0]._on_start_clicked()

    # (Name, Aufruf, OK erlaubt, Zusatz im offenen Dialog)
    # Diagnose-Center mit Test F zuletzt: ein Abbruch dort verdeckt sonst den Rest.
    faelle = [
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
        ("Diagnose-Center Test F", win._open_diagnose_center, True, test_f_starten),
    ]
    modi = ("sofort", "abbrechen", "ok")
    for name, aufruf, ok_erlaubt, extra in faelle:
        for runde in range(1, runden + 1):
            modus = modi[(runde - 1) % 3]
            AKTUELL.update(fall=name, runde=runde, modus=modus)
            print(f">> {name} R{runde} {modus}", flush=True)
            ziel["dlg"] = None
            QTimer.singleShot(0, lambda m=modus, o=ok_erlaubt, e=extra,
                              s=time.perf_counter(): treiber(m, o, e, s))
            try:
                aufruf()
            except Exception:
                _excepthook(*sys.exc_info())
            ziel["dlg"] = False
            _pump(400)                  # deleteLater und Rest-Timer laufen lassen
            gc.collect()
            _pump(100)


def einzellauf(args) -> None:
    app, win = _starte_app(args)
    _pump(3000)                         # Sequenzen deferred laden lassen
    if args.fall == "editor":
        fall_editor(app, win, args.runden)
    else:
        fall_dialoge(app, win, args.runden)
    print(f"ALLE RUNDEN DURCH, Fehler: {len(FEHLER)}", flush=True)
    sys.stdout.flush()
    os._exit(0)                         # Abbau der App nicht mitmessen


def main():
    p = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    p.add_argument("fall", choices=("editor", "dialoge"))
    p.add_argument("--db", required=True, help="DB der Testumgebung (wird in die Sandbox kopiert)")
    p.add_argument("--runden", type=int, default=10, help="Runden je Dialog und Lauf")
    p.add_argument("--laeufe", type=int, default=3, help="Laeufe als eigene Prozesse")
    p.add_argument("--repo", default=str(REPO_ROOT),
                   help="Code-Stand, dessen src/ getestet wird (Default: dieser Klon)")
    p.add_argument("--timeout", type=int, default=900, help="Sekunden je Lauf")
    p.add_argument("--log-dir", default="", help="Default: results/massentest/")
    p.add_argument("--einzeln", action="store_true", help=argparse.SUPPRESS)
    args = p.parse_args()
    if args.einzeln:
        einzellauf(args)
    else:
        sys.exit(serie(args))


if __name__ == "__main__":
    main()
