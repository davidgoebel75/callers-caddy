# Callers Caddy — Coding Standards

Regeln, die sich am Code pruefen lassen. **Vor dem Schreiben oder Aendern von Code lesen**, im Code-Review gezielt abhaken. Hintergrund und Herleitungen stehen in `docs/` (Verweise bei den Abschnitten).

## Sprache und Konventionen

- Sprache im Code: Englisch (Variablen, Methoden), Deutsch (Kommentare, UI-Texte)
- Begriffe aus `GLOSSARY.md` verwenden, nicht die Varianten aus dessen Avoid-Liste.
- **Song-Katalog** (`music-extended-data/music_extended_data.csv`, geladen über `song_catalog.py`): nicht von Hand editieren. Aktualisiert wird er per `tools/update_song_catalog.py`, das nach jedem Update der externen Quelldatei aufgerufen wird und als Auto-PR `chore/song-catalog-*` einreicht. Match-Verbesserungen gehören nach `song_match.py`.
- UI-Framework: PySide6 (Qt 6 Widgets), kein WebView
- DB: SQLite via built-in sqlite3
- Audio: Eigener Streaming-WSOLA (kein Rubber Band/SoundTouch)
- `app_dir`: Im Dev-Modus = `os.getcwd()` (2_Test/), im EXE-Modus = neben der EXE

## Modularisierung (BL-201)

`main.py` wurde bewusst von ~29.000 auf ~7.300 Zeilen entschlackt: eigenstaendige Widgets/Dialoge/Worker liegen jetzt in Themenmodulen unter `src/` (`player_widget.py`, `songdata_widget.py`, `playlist_widget.py`, `sequences_widget.py`, `potential_widget.py`, `loopfinder_widget.py`, `lyrics_widget.py`, `reports_widget.py`, `dialogs_location_program.py`; geteilte Helfer/SVGs/Konstanten in `ui_helpers.py`, Perf in `perf.py`). In `main.py` bleiben nur `P29MainWindow` (Orchestrator), `main()` und Start-Glue.

**Fachpakete (intern#220, `docs/adr/0001-fachpakete-in-src.md`):** Neue Module kommen in ein Fachpaket unter `src/caddy/` (Namen wie die Ordner in `tests/`; ein Thema ohne Testordner wie `camera/` bekommt ihn mit seinem ersten Test), bestehende ziehen erst um, wenn sie ohnehin angefasst werden. Erste Bewohner: `caddy/breaks/` (Pausen-Uhr), `caddy/clock/` (Uhr-Dock: Anzeigetext ohne Qt, Widget), `caddy/camera/` (Foto), `caddy/rules/` (Bedingungen und Aktionen der Regeln; `main.py` registriert nur), `caddy/bulk/` (Geruest der Massenlaeufe: Schleife ohne Qt, Qt-Mantel `BulkWorker`), `caddy/lyrics/` (Sync-Point-Schluessel und Body-Laenge, `sync_keys.py`), `caddy/settings/` (Verzeichnis der INI-Schluessel mit Standardwert) und `caddy/songs/` (Playlist-Datei `playlist_file.py`; Empfehlungsregel `recommendation.py`: Score, Sortierung, Songwahl; Songliste, Abendplaner und Regel-Aktion rufen sie). Import immer absolut (`from caddy.breaks.break_widget import BreakWidget`).
- Zustandslogik ohne Qt in ein eigenes Modul mit `QT_FREE = True` (Muster: Reducer `caddy/breaks/break_clock.py`, Widget ruft nur `reduce()`); `tests/app/test_qt_free.py` prueft, dass es nirgends PySide6 importiert, und dass jedes Modul unter `src/caddy/` ohne PySide6-Import die Marke traegt (ausser `__init__.py`). Ein Reducer nur bei wirklich verzwicktem Zustand, sonst einfacher Wert oder reine Funktion; nicht spuerbar langsamer werden, im Zweifel mit `tools/benchmark` messen (`docs/adr/0002-zustandslogik-als-reducer.md`).
- Beim Umzug alle Importe nachziehen, auch Lazy-Imports in Funktionen und `monkeypatch`-Strings in Tests (`git grep <altes_modul>`).

**Regel fuer Neuentwicklung:** Neue Widgets, Dialoge, Worker oder groessere Hilfslogik NICHT in `main.py` schreiben, sondern gleich in ein passendes bestehendes Modul oder ein neues `*_widget.py` / `dialogs_*.py`. Faustregeln:
- Module bleiben **zirkelfrei**: kein `import main` in `src/`, auch nicht in einer Funktion. Das laufende Programm heisst `__main__`; ein `import main` fuehrt `main.py` ein zweites Mal aus und loest den Doppelstart-Schutz aus (intern#321, geprueft in `tests/app/test_architecture.py`). Die Version liefert `caddy/app_version.py`, anderes reicht `main.py` beim Verdrahten herein.
- Von mehreren Modulen genutzte Helfer/Konstanten/SVGs → nach `ui_helpers.py` (Blatt-Modul, haengt nur an perf/i18n/song_types/PySide6).
- DB-Methoden: `SongDatabase` in `song_db.py` erbt Themenbloecke aus Mixin-Modulen `song_db_*.py` (z. B. `song_db_potential.py`, intern#165). Neue Methoden in den passenden Block; Aufrufer nutzen immer nur `db.methode()`. Mixins haben kein eigenes `__init__`: Zustand, den sie brauchen (`self._conn`, `schema_problems`, Band-Cache), legt `SongDatabase.__init__` an. Mixins duerfen Methoden von `SongDatabase` aufrufen (z. B. `SchemaMixin` → `_insert_default_dance_programs()`). Konstanten aus `song_db` per Lazy-Import in der Methode holen.
- `main.py` importiert das Widget zurueck und verdrahtet es im Hauptfenster — wie die bestehenden `from *_widget import ...`-Zeilen.
- Beim Verschieben von Code **Decorator-Zeilen mitnehmen** (`@dataclass` etc.) — der AST-Startpunkt zeigt sonst auf `class`/`def`, nicht auf `@decorator`.
- Nach dem Aufteilen: `py_compile` + `pyflakes` (undefined = Fehler, unused imports trimmen), dann realer Import-Test.

## Auslieferung an Bestandsinstallationen

**Eine Aenderung an Daten oder Referenzen muss beim Update von selbst wirken.** Bestandskunden lesen keine Changelogs und klicken keinen Import an. Beim MS50-Umbau mussten Referenzdaten nachtraeglich von Hand importiert werden. Die meisten haben das nicht mitbekommen, es gab vermehrt Supportanfragen. Darum schon bei der Konzeption festlegen, wie die Loesung zu bestehenden DBs und INIs kommt, und eine Loesung bevorzugen, die im Code steckt:

- **Regel im Code** (z. B. Filterlogik) vor geaenderten Daten: wirkt ab der ersten Ausfuehrung, ohne Migration.
- **Neue Spalte:** nur ins `_CREATE_*`, `_add_missing_columns()` ergaenzt sie beim Start (`docs/12_erfahrungen.md`).
- **Daten-Korrektur:** idempotentes SQL in `_DATA_FIXES` (`song_db_schema.py`), laeuft bei jedem Start.
- **Referenzdaten (Calls, Programme, Teaching Order):** in `src/reference_calls.json` aendern und `REFERENCE_DATA_VERSION` erhoehen, `reseed_reference_data()` spielt sie beim naechsten Start ein. Eintraege, die nur im Code angelegt werden, loescht der Reseed.
- **Einmalige Heilung, die rechnen muss:** Start-Methode mit Flag in `app_meta` (Muster `_backfill_auto_mappings_once()`).
- **Neuer INI-Schluessel:** Standardwert im Code, kein Pflicht-Eintrag in der INI. Neue Schluessel kommen in das Verzeichnis `src/caddy/settings/ini_keys.py` (Typ, Standardwert, `seed=True` fuer die Saat in `_write_ini_defaults()`), gelesen mit `ini_keys.get(settings, key)`. Module, die noch `settings.value(key, default)` mit Literal nutzen, ziehen um, wenn sie ohnehin angefasst werden (intern#144).

Braucht eine Loesung trotzdem einen Schritt des Anwenders (Import, Knopf), steht im Issue warum, und die App weist beim Start darauf hin. Ein Hinweis im Changelog allein reicht nicht. Tests fuer den Update-Weg von Altstaenden liegen in `tests/db/`.

## Audio-Prioritaet (TIC-0025, v0.80)

Die Eiserne Regel steht in `CLAUDE.md`, Herleitung und Diagnose in `docs/19_audio_prioritaet.md`.

### Architektur-Garantien (NICHT brechen)

1. **`_feed_stretcher()` laeuft im dedizierten `AudioFeeder`-Daemon-Thread** (siehe `audio_engine.py`). NICHT vom UI-Timer aus aufrufen. Falls eine neue Stelle Feeding triggern muss: stattdessen sicherstellen, dass `playing/paused` korrekt gesetzt sind — der Feeder kuemmert sich selbst.
2. **`FEED_AHEAD_SECONDS = 5.0`** — Stretcher puffert 5 s vor. Diesen Wert NIE reduzieren ohne explizite Genehmigung. 5 s sind die Toleranzgrenze gegen Main-Thread-Blockaden, nicht eine willkuerlich grosse Zahl.
3. **State-Updates (`_feed_pos`, `audio_data`, `stretcher`) IMMER unter `self._lock`** in `AudioEngine`. Race-Conditions zwischen Feeder-Thread und Main-Thread sind sonst garantiert.

### Hintergrund-Ergebnisse verwerfen

Meldet ein Worker sein Ergebnis per Signal mit Token (Muster `SquareFlowWidget._on_ready`), zaehlt **jeder** Zustandswechsel, der einen laufenden Auftrag entwertet, das Token hoch, auch wenn kein neuer Auftrag folgt: Liste leer, Funktion ausgeschaltet. Sonst kommt das alte Ergebnis nach dem Wechsel durch. Wartet der Auftrag im Worker noch, wird er dort auch abgebrochen (Muster `_cancel_request`, #205): Das Token verwirft nur das Ergebnis, der Lauf startet sonst trotzdem. Anlass: Review zu #205/#206, `set_sequence([])` und danach ein `TypeError` in `_on_ready`.

### Pflicht-Pattern fuer neue Rule-Aktionen / UI-Handler

Jede neue Aktion, die >5 ms auf dem Main-Thread kosten KOENNTE, muss eines dieser Muster verwenden:

| Kosten-Quelle | Pflicht-Pattern | Beispiel |
|---|---|---|
| Qt-Layout (`restoreState`, `restoreGeometry`, `setFloating`) | `QTimer.singleShot(0, lambda: self._foo_deferred(params))` | `_rule_layout_load`, `_rule_dual_view_toggle` |
| Blockierender C-Call (`winsound.Beep`, `time.sleep`, lange `subprocess`) | `threading.Thread(target=..., daemon=True).start()` | `_rule_system_ping` |
| Grosse Tabellen-Updates (>50 Zeilen) | Diff-basiert: `_row_by_id`-Dict, nur geaenderte Zellen schreiben | `SongListWidget.set_last_played_map` |
| DB-Heavy-Operationen (>20 ms) | `QThread` mit Signal-Completion (NIE direkt im Trigger). Ausnahme: Ersetzt ein neuer Auftrag einen wartenden (nur der letzte zählt), ist ein `threading.Thread` mit `threading.Condition` und Qt-Signal zurück zulässig; eigene Verbindung über `open_worker_connection`, Begründung im Modul-Docstring | `BpmWorker`, `LoopFinderWorker`; Ausnahme: `caddy/sequences/prefetch_worker.py` (`caddy/choreo/flow_worker.py` ist noch umzustellen, intern#272) |
| Periodische UI-Refreshes | Throttling, oder `QTimer.singleShot` zur Entkopplung | (siehe `_refresh_last_played`) |

## Bekannte Qt-Fallen

- **QDockWidget-Features nach restoreState()**: Qt's `restoreState()` ueberschreibt die Dock-Features (Movable/Floatable/Closable). Nach JEDEM `restoreState()`-Aufruf MUSS `_reapply_dock_features()` aufgerufen werden. Ohne diesen Aufruf verlieren Docks ihre Dock-Faehigkeiten im kompilierten Build. Bug trat 3x auf — IMMER beachten!

- **setFloating(True) kostet ~90ms pro Aufruf (Windows)**: Der erste `setFloating(True)`-Aufruf auf einem QDockWidget, der einen nativen Window-Handle anlegt, kostet auf Windows ~90ms (Fenster-Manager-Overhead). Die Kosten sind einmalig und "wandern" ins naechste Bucket wenn man sie per QTimer deferriert — Gesamtzeit bleibt gleich. Lazy-Docks (Placeholder-Pattern) sollten `setFloating(True)` und `restoreGeometry()` trotzdem per `QTimer.singleShot(0, ...)` nach `show()` verschieben, aber NICHT erwarten, dass damit die Gesamtladezeit sinkt. Die Ursache wurde in P0.62 gruendlich analysiert (4 Test-Runs).

- **StyleSheet haengt `setFont()` aus — Schriftgroesse IMMER per `font-size` im StyleSheet setzen**: Hat ein Widget ein StyleSheet gesetzt (schon ein blosses `color: …` reicht), ignoriert Qt spaetere `setFont()`/`setPixelSize()`-Aufrufe stillschweigend — die Schrift bleibt auf Standardgroesse. Das kostet jedes Mal eine Debug-Schleife. **Regel:** Wenn ein Widget ein StyleSheet hat und die Schriftgroesse dynamisch/berechnet ist, die Groesse ins selbe StyleSheet schreiben (`f"color: {c}; font-size: {px}px;"`), NICHT ueber `setFont()`. `QFontMetrics` zum Ausmessen ist ok — nur das Anwenden muss ueber das StyleSheet laufen. Trat u.a. bei BL-189 auf (dynamischer Header im `SequenceViewWidget`).

- **`tabifyDockWidget()` nur mit Docks, die in keiner Tab-Gruppe stecken (intern#240)**: Qt kommt damit nur zurecht, wenn beide Docks am Hauptfenster angedockt sind und das zweite noch nicht getabbt ist. Sonst zerstoert Qt bis 6.10.2 seine interne Dock-Liste, und die App stuerzt spaeter an wechselnder Stelle mit einer Access Violation ab (ohne Python-Traceback, nur `faulthandler` zeigt die Zeile). Im Nachbau aus intern#241 tritt der Absturz ab 6.10.3 nicht mehr auf; der Commit „Harden QMainWindowLayout::tabifyDockWidgets()“ (QTBUG-143841) kommt erst mit 6.12 dazu. Wir sind auf 6.12.0 gepinnt, die Regel gilt trotzdem weiter, damit der Code nicht von einer bestimmten Qt-Version abhaengt. **Regel:** Wer Docks neu anordnet, nimmt sie zuerst per `removeDockWidget()` aus dem Layout und haengt Tab-Mitglieder nur per `tabifyDockWidget()` ein, ohne `addDockWidget()` davor (Muster `_reset_layout`). Gespeicherte Layouts ueber `restoreState()` sind nicht betroffen.

- **Lokal gebaute Dialoge mit `exec()` laufen ueber `owned_dialog` (intern#304)**: Ein Dialog mit Parent bleibt nach `exec()` sonst am Parent haengen, samt Kindern, Timern und Python-Verweisen. Nach einigen liegengebliebenen Sequenz-Editoren stuerzte die App mit einer Access Violation ab (intern#303). **Regel:** `with owned_dialog(Dlg(..., self)) as dlg:` (aus `ui_helpers`), fuer einen vorher aufgebauten Dialog `with owned_dialog(dlg):`. Ergebnisse im `with`-Block lesen. Meldungen ohne eigene Knoepfe lieber als statischer Aufruf (`QMessageBox.warning(...)`), der raeumt selbst ab. Regel 5 in `tests/app/test_architecture.py` prueft das mechanisch.

- **Event-Handler ueberschreiben (`mousePressEvent`, `mouseDoubleClickEvent`, `keyPressEvent` …) → `super()` aufrufen**: Qt fuehrt in seinem eigenen Handler Buch (gemerkter Klick-Index, Auswahl, Fokus). Faellt der Aufruf weg, stimmt dieser Zustand nicht mehr, und Folge-Events laufen falsch. Bei intern#213 loeste das Loslassen nach dem Doppelklick ein zweites `cellClicked` aus, das den gerade gestarteten Song neu lud und stoppte. Weglassen nur, wenn Qts Verhalten bewusst unterdrueckt werden soll, dann mit Kommentar.

- **QTableWidget-Pattern** (aus P27):
  ```python
  table.setUpdatesEnabled(False)
  table.setRowCount(0)
  table.setRowCount(n)
  for idx in range(n):
      table.setItem(idx, col, QTableWidgetItem(...))
  table.setUpdatesEnabled(True)
  ```

## Uebersetzungen (i18n)

- Texte laufen ueber `_t("key")` aus `src/translations.json`, jeder Key mit `de`, `en` und `ja`. `_t()` faellt still auf Deutsch zurueck — eine fehlende Sprache faellt also erst dem englischen oder japanischen Nutzer auf.
- Deutsche Texte, die der Nutzer sieht (`de` in `translations.json`, `CHANGELOG.md`), mit echten Umlauten und `ß` schreiben: „Größe“, „schließen“, nicht „Groesse“, „Grösse“ oder „schliessen“. Code, Kommentare und Commit-Messages bleiben ASCII.
- **Neuer INI-Schluessel → erscheint automatisch im Einstellungsdialog → `setting_label_<sektion>_<key>` + `setting_tip_<sektion>_<key>` in de/en/ja pflegen.** Combobox-Auswahltexte in `SETTINGS_META` in `_build_widget` per `_t()` uebersetzen (Muster `lyrics/dynamic_mode`). Test `tests/settings/test_settings_i18n.py` prueft das.

## Tests

Neue Tests in den passenden Fachordner unter `tests/`, nicht flach nach `tests/`: `app/` Infrastruktur, Dialoge, Architektur-Regeln · `assignments/` Zuordnung, Figuren-Menge · `db/` DB-Schema, Update-Weg von Altständen · `lyrics/` Lyrics, Singing-Abschnitte, Heads/Sides · `breaks/` Pausen-Uhr, Wartemusik · `clock/` Uhr-Dock · `docks/` Dock-Titelleiste · `locations/` Lokationen, Lokations-Gruppe (ohne Qt) · `bulk/` Massenlaeufe (Geruest, Worker) · `playback/` Wiedergabe, Loop, Player · `rules/` Regeln (Trigger, Bedingungen, Aktionen) · `sequences/` Sequenzen, Filter, Import · `settings/` INI, Einstellungsdialog, Skins · `songs/` Song-Katalog, Metadaten, ZIP-Import, Playlist · `choreo/` Choreo-Engine (Mapping, Pruefband, Zeitachse) · `beats/` Beats je Call nach CALLERLAB (Variantenregeln, Pflegedatei). Tests laufen aus dem Stamm, aus `tests/` und aus jedem Unterordner.

- **Widgets und Test-DBs gehen durch die Fixture `keep`** (`tests/conftest.py`), die sie am Testende abraeumt. Was liegen bleibt, sammelt ein spaeterer `gc.collect()` an zufaelliger Stelle ein, und die volle Suite stuerzt nur auf manchen Rechnern ab (PR #119). `tests/app/test_keep_regel.py` prueft `SongDatabase(...)` und `deleteLater()` mechanisch; Widgets bleiben Sache des Reviews.
- **Verdrahtung in `main.py` testen:** Haengt ein Fix oder Feature an einer Zeile in `main.py` (`connect`, `start()`, Callback, uebergebener Parameter), gibt es einen Test, der ohne diese Zeile fehlschlaegt. Ein Test, der die Verdrahtung nachbaut oder die Methode durch ein leeres Lambda ersetzt, zaehlt nicht. Anlass: In den Reviews zu #207 und #209 blieb die volle Suite gruen, als die Zeile geloescht bzw. der Parameter auf `None` gesetzt war.
- **Mutation Testing** (mutmut, lokal bei Bedarf) prueft, ob Tests ein Ergebnis wirklich pruefen statt es nur auszufuehren. Einrichtung, Ablauf und Windows-Fallen stehen in `setup.cfg`.
