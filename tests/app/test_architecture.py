"""Architektur-Regeln (intern#135, Teil von intern#146).

Vier Regeln, damit neue Lecks zwischen Oberflaeche, Fachlogik und Datenbank
gar nicht erst entstehen:

1. Die Module in QT_FREE_MODULES importieren kein PySide6 — auch nicht in
   einer Funktion — und aus src/ nur andere Module dieser Liste. So faellt
   auch der Umweg ueber ui_helpers oder ein Widget auf. Ein Import aus dem
   Dach-Paket caddy zaehlt nur, wenn das Modul QT_FREE = True traegt.
2. Ausserhalb von song_db.py greift niemand auf ._conn zu. Gemeint ist die
   Verbindung von SongDatabase (db._conn); eigene Verbindungen einer Klasse
   (self._conn, z. B. in migration/) zaehlen nicht.
3. sqlite3 wird nur in song_db.py, song_db_schema.py, song_db_sequences.py,
   migration/ und tools/ importiert — auch nicht in einer Funktion. Wer sonst
   eine eigene Verbindung oeffnet, geht an song_db vorbei.
4. Sync-Point-Schluessel ("lyric_sync_...") und die Body-Laenge 448 entstehen nur in
   caddy/lyrics/sync_keys.py (intern#140). Alle anderen bauen sie damit.
5. Ein lokal gebauter Dialog, der per exec() laeuft, steht in
   `with owned_dialog(...)` (intern#304). Sonst bleibt er am Parent haengen,
   und liegengebliebene Dialoge brachten die App zum Absturz (intern#303).
6. Niemand in src/ importiert main, auch nicht in einer Funktion (intern#321):
   das Programm laeuft als __main__, der Import fuehrte main.py ein zweites Mal
   aus und loeste den Doppelstart-Schutz aus.

Ratsche wie in test_settings_reachable.py: die heutigen Verstoesse gegen
Regel 2 und 3 stehen in _KNOWN_CONN_ACCESS bzw. _KNOWN_SQLITE_IMPORTS
(Regel 5 hat keine mehr, intern#304). Wer eine
Stelle behebt, muss ihren Zaehler senken — sonst faellt der Test. Die Listen
sollen schrumpfen, nicht wachsen.
"""
import ast
import pathlib
import re
from collections import Counter

_SRC = pathlib.Path(__file__).resolve().parents[2] / "src"

# Fachlogik und Infrastruktur ohne Qt. Ein neues Modul ohne Qt gehoert hier
# dazu, damit es so bleibt. Bewusst nicht dabei: perf (holt fuer den
# Crash-Header system_report nach, das Qt braucht) und tutorial_definitions
# (baut auf tutorial_engine auf, einem Qt-Overlay).
QT_FREE_MODULES = {
    "audio_favorites", "dialog_owner",
    "audio_engine", "bpm_detector", "button_grid", "call_selection",
    "ceder_lookup", "heads_sides", "i18n", "loop_finder", "loop_windows",
    "lyrics_files",
    "mapping_io",
    "pitch_shifter", "playlist_navigation", "program_selection",
    "rule_definitions", "rule_engine",
    "sequence_import", "sequence_mapper",
    "reading_band_path",
    "shortcode_parser", "singing_body_detect", "singing_sections",
    "skin_manager", "song_catalog", "song_db", "song_types", "song_db_potential",
    "song_db_schema", "song_db_sequences", "song_db_timing", "song_match",
    "subfolder_duplicate_repair", "sync_point_lines", "time_stretcher",
    "zip_import",
}

# ._conn-Zugriffe ausserhalb von song_db.py, vorgefunden. Abbau: intern#138.
_KNOWN_CONN_ACCESS = {
}

# Hier darf sqlite3 importiert werden (Pfade relativ zu src/).
_SQLITE_ALLOWED = ("song_db.py", "song_db_schema.py", "song_db_sequences.py",
                   "migration/", "tools/")

# sqlite3-Importe ausserhalb davon, vorgefunden. Abbau: intern#139.
_KNOWN_SQLITE_IMPORTS = {
    "potential_widget.py": 5,
}


def _parse(path: pathlib.Path) -> ast.AST:
    return ast.parse(path.read_text(encoding="utf-8"), str(path))


def _imports(tree: ast.AST):
    """Oberste Paketnamen aller Imports, auch der in Funktionen."""
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                yield alias.name.split(".")[0]
        elif isinstance(node, ast.ImportFrom) and node.module and not node.level:
            yield node.module.split(".")[0]


def _is_qt_free_caddy_module(module: str) -> bool:
    """`caddy.<paket>.<modul>` mit `QT_FREE = True` (Markierung prueft test_qt_free.py).
    caddy ist kein Freibrief: nur markierte Module zaehlen als Qt-frei."""
    path = _SRC.joinpath(*module.split(".")).with_suffix(".py")
    if not path.is_file():
        return False
    return any(isinstance(n, ast.Assign)
               and any(getattr(t, "id", None) == "QT_FREE" for t in n.targets)
               and getattr(n.value, "value", None) is True
               for n in _parse(path).body)


def _caddy_imports(tree: ast.AST):
    """Volle Modulnamen der Imports aus dem Dach-Paket caddy."""
    for node in ast.walk(tree):
        if isinstance(node, ast.ImportFrom) and node.module and not node.level \
                and node.module.split(".")[0] == "caddy":
            yield node.module
        elif isinstance(node, ast.Import):
            for alias in node.names:
                if alias.name.split(".")[0] == "caddy":
                    yield alias.name


def test_qt_free_modules_stay_qt_free():
    own_modules = {p.stem for p in _SRC.glob("*.py")} | {
        p.name for p in _SRC.iterdir() if (p / "__init__.py").exists()}
    assert QT_FREE_MODULES <= own_modules, (
        f"unbekannte Module in QT_FREE_MODULES: {QT_FREE_MODULES - own_modules}")
    violations = []
    for name in sorted(QT_FREE_MODULES):
        tree = _parse(_SRC / f"{name}.py")
        for mod in _imports(tree):
            if mod == "caddy":
                continue    # unten genauer: nur QT_FREE-Module des Dachs
            if mod == "PySide6" or (mod in own_modules and mod not in QT_FREE_MODULES):
                violations.append(f"{name}.py importiert {mod}")
        for mod in _caddy_imports(tree):
            if not _is_qt_free_caddy_module(mod):
                violations.append(f"{name}.py importiert {mod} (nicht QT_FREE)")
    assert not violations, "\n".join(violations)


def test_conn_only_in_song_db():
    found = Counter()
    for path in _SRC.rglob("*.py"):
        rel = path.relative_to(_SRC)
        if rel.parts[0] == "_fallback" or rel.name == "song_db.py":
            continue
        for node in ast.walk(_parse(path)):
            if (isinstance(node, ast.Attribute) and node.attr == "_conn"
                    and not (isinstance(node.value, ast.Name)
                             and node.value.id == "self")):
                found[rel.as_posix()] += 1
    assert dict(found) == _KNOWN_CONN_ACCESS, (
        f"._conn ausserhalb von song_db.py: {dict(found)}, erwartet "
        f"{_KNOWN_CONN_ACCESS}. Neue Abfragen gehoeren als Methode nach song_db; "
        f"behobene Stellen aus _KNOWN_CONN_ACCESS streichen.")


def test_sqlite_only_in_song_db():
    found = Counter()
    for path in _SRC.rglob("*.py"):
        rel = path.relative_to(_SRC).as_posix()
        if rel.startswith("_fallback/") or rel.startswith(_SQLITE_ALLOWED):
            continue
        for mod in _imports(_parse(path)):
            if mod == "sqlite3":
                found[rel] += 1
    assert dict(found) == _KNOWN_SQLITE_IMPORTS, (
        f"sqlite3-Importe ausserhalb von song_db: {dict(found)}, erwartet "
        f"{_KNOWN_SQLITE_IMPORTS}. Abfragen gehoeren als Methode nach "
        f"song_db; behobene Stellen aus _KNOWN_SQLITE_IMPORTS streichen.")


def test_niemand_importiert_main():
    found = [path.relative_to(_SRC).as_posix() for path in _SRC.rglob("*.py")
             if path.relative_to(_SRC).parts[0] != "_fallback"
             and "main" in _imports(_parse(path))]
    assert not found, (
        f"`import main` in {found}: startet main.py ein zweites Mal. Die Version "
        f"liefert caddy/app_version.py, anderes reicht main beim Verdrahten herein.")


_SYNC_KEYS = "caddy/lyrics/sync_keys.py"
# Schluessel-Fragmente (auch in SQL- und Regex-Texten): "lyric_sync_",
# "lyric_sync_m1_l1_%", "lyric_sync_m{...}", "lyric_sync_m(\\d+)"; nicht
# die Uebersetzungs-Schluessel (lyric_sync_move_line, lyric_sync_detect_*).
_SYNC_KEY_LITERAL = re.compile(r"lyric_sync_(m(\d|\()|%|['\"]|$)")


def test_sync_keys_and_body_length_only_in_sync_keys():
    found = []
    for path in _SRC.rglob("*.py"):
        rel = path.relative_to(_SRC).as_posix()
        if rel.startswith("_fallback/") or rel == _SYNC_KEYS:
            continue
        tree = _parse(path)
        docstrings = {id(n.body[0].value) for n in ast.walk(tree)
                      if isinstance(n, (ast.Module, ast.ClassDef, ast.FunctionDef,
                                        ast.AsyncFunctionDef))
                      and n.body and isinstance(n.body[0], ast.Expr)}
        for node in ast.walk(tree):
            if not isinstance(node, ast.Constant) or id(node) in docstrings:
                continue
            if isinstance(node.value, str) and _SYNC_KEY_LITERAL.search(node.value):
                found.append(f"{rel}:{node.lineno} Schluessel {node.value!r}")
            # tools/ sind Experimente mit eigenen Konstanten, nicht Teil der App
            elif (node.value == 448 and type(node.value) is int
                    and not rel.startswith("tools/")):
                found.append(f"{rel}:{node.lineno} Body-Laenge 448")
    assert not found, (
        "Schluessel und Body-Laenge gehoeren nach caddy/lyrics/sync_keys.py "
        "(make_key, like_pattern, SINGING_BODY_BEATS):\n" + "\n".join(found))


# exec() ohne Argumente auf diesen Klassen ist kein Dialog (Ereignisschleife,
# Menue, Ziehen). QMenu.exec(pos) und QDrag.exec(aktionen) haben ohnehin
# Argumente; die Liste faengt nur den seltenen Aufruf ohne.
_EXEC_NOT_A_DIALOG = {"QApplication", "QCoreApplication", "QGuiApplication",
                      "QEventLoop", "QMenu", "QDrag"}


def _class_name(call: ast.Call):
    func = call.func
    return getattr(func, "id", None) or getattr(func, "attr", None)


def _own_nodes(fn):
    """Knoten der Funktion ohne die verschachtelter Funktionen (die prueft
    die Schleife unten selbst, sonst zaehlten sie doppelt)."""
    todo = list(ast.iter_child_nodes(fn))
    while todo:
        node = todo.pop()
        yield node
        if not isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.Lambda)):
            todo.extend(ast.iter_child_nodes(node))


def _unowned_dialog_execs(tree: ast.AST):
    """Zeilen mit `x.exec()` (x lokal gebaut) oder `Klasse(...).exec()`,
    die nicht in `with owned_dialog(...) as x` stehen."""
    for fn in ast.walk(tree):
        if not isinstance(fn, (ast.FunctionDef, ast.AsyncFunctionDef)):
            continue
        built, owned = {}, []
        for node in _own_nodes(fn):
            if (isinstance(node, ast.Assign) and isinstance(node.value, ast.Call)
                    and len(node.targets) == 1
                    and isinstance(node.targets[0], ast.Name)):
                built[node.targets[0].id] = _class_name(node.value)
            elif isinstance(node, ast.With):
                for item in node.items:
                    expr = item.context_expr
                    if not (isinstance(expr, ast.Call)
                            and _class_name(expr) == "owned_dialog"):
                        continue
                    # `as x` oder Kurzform `owned_dialog(x)` fuer einen
                    # vorher aufgebauten Dialog
                    var = item.optional_vars or (expr.args[0] if expr.args else None)
                    if isinstance(var, ast.Name):
                        owned.append((var.id, node.lineno, node.end_lineno))
        for node in _own_nodes(fn):
            if not (isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute)
                    and node.func.attr == "exec" and not node.args
                    and not node.keywords):
                continue
            target = node.func.value
            if isinstance(target, ast.Call):
                cls = _class_name(target)
            elif isinstance(target, ast.Name) and not any(
                    name == target.id and first <= node.lineno <= last
                    for name, first, last in owned):
                cls = built.get(target.id)
            else:
                continue
            if cls and cls not in _EXEC_NOT_A_DIALOG:
                yield node.lineno


def test_dialoge_laufen_ueber_owned_dialog():
    found = []
    for path in _SRC.rglob("*.py"):
        rel = path.relative_to(_SRC).as_posix()
        if rel.startswith("_fallback/"):
            continue
        found += [f"{rel}:{line}" for line in _unowned_dialog_execs(_parse(path))]
    assert not found, (
        "Dialoge mit exec() ohne owned_dialog: " + ", ".join(sorted(found))
        + ". `with owned_dialog(Dlg(...)) as dlg:` (ui_helpers), fuer einen "
        "vorher aufgebauten Dialog `with owned_dialog(dlg):`.")


def test_owned_dialog_pruefung_erkennt_die_muster():
    tree = ast.parse(
        "def f(self):\n"
        "    a = Dlg(self)\n"
        "    a.exec()\n"                      # 3: Variable
        "    Dlg(self).exec()\n"              # 4: ohne Variable
        "    with owned_dialog(Dlg(self)) as b:\n"
        "        b.exec()\n"                  # ok
        "    app = QApplication([])\n"
        "    app.exec()\n"                    # ok: Ereignisschleife
        "    menu = QMenu(self)\n"
        "    menu.exec(pos)\n"                # ok: Menue mit Position
        "    self.dlg.exec()\n"               # ok: bewusst gehalten
        "    b = QMessageBox(self)\n"
        "    b.exec()\n"                      # 13: b nach dem with neu gebaut
        "    def inner():\n"
        "        c = Dlg(self)\n"
        "        c.exec()\n"                  # 16: verschachtelt, einmal gezaehlt
        "    d = Dlg(self)\n"
        "    with owned_dialog(d):\n"
        "        d.exec()\n"                  # ok: vorher aufgebaut, Kurzform
        "    d.exec()\n")                     # 20: nach dem with
    assert sorted(_unowned_dialog_execs(tree)) == [3, 4, 13, 16, 20]
