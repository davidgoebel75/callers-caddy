# Callers Caddy — Changelog

Versionierung ab dem Launch: `Major.Minor.Patch`, z. B. `2.0.16`.
Major nur bei großen Umbauten, Minor bei großen neuen Funktionen, Patch bei kleinen Funktionen und Fehlerbehebungen.
`0.XX` war die Prototyp-Phase (bis 0.162). Die Versionen 1.xx gehören zur alten Version.

---

## (Unreleased — seit 2.1.0)

### Verbesserungen
- **Sequenzen-Fenster neu aufgebaut: Filterspalte, Mehrfachauswahl, Typ und Schwierigkeit als Spalten.** Alle Filter stehen jetzt in einer Spalte links. Ihr Kopf zeigt, wie viele Filter aktiv sind; „alle zurücksetzen“ leert sie auf einmal, der Pfeil klappt die Spalte zu. Zugeklappt bleibt eine schmale Leiste mit Trichter und derselben Zahl, ein Klick darauf öffnet die Spalte wieder. Der Zustand bleibt über einen Neustart erhalten. Ist das Fenster schmal, legt sich die ausgeklappte Spalte über die Liste. Passt die Spalte nicht in die Höhe, scrollt sie.
  - **Enthält** nimmt mehrere Figuren auf. Jede gewählte Figur steht abgesetzt in einer eigenen Zeile und lässt sich mit × entfernen. Ab zwei Figuren wählst du unter „Sequenz enthält:“, ob **eine davon** oder **alle** vorkommen müssen. Das Suchfeld bietet nur Figuren bis zum gesetzten Limit an.
  - **Schwierigkeit** und **Tags** wählst du mit Haken, auch mehrere; **Typ** einen (nochmal klicken = alle). Ein Klick irgendwo in die Zeile genügt. Alle zeigen die Anzahl der Sequenzen und nur Werte, die unter den übrigen Filtern noch Treffer haben. „zurücksetzen“ neben der Überschrift erscheint, sobald etwas gewählt ist, und leert den Filter.
  - Die Liste zeigt **Typ** und **Schwierigkeit** als eigene Spalten; ein Klick auf die Kopfzeile sortiert danach. Der **Tooltip** einer Sequenz zeigt sie ganz, ein Call je Zeile, nummeriert. Auch Sequenzen mit mehr als 15 Calls erscheinen jetzt vollständig.
  - **+Notiz**, **→ Filter** und **Löschen** stehen zusammen unten. +Notiz und Löschen wirken auf die markierten Sequenzen und zeigen, wie viele markiert sind. „→ Filter“ übernimmt auch mehrere Enthält-Figuren und „alle“ in die Notiz.
  - Die Zoom-Knöpfe sind weg; gezoomt wird wie bisher mit Strg+Mausrad. Weicht die Schriftgröße von 100 % ab, steht sie unten neben den Aktionen; ein Klick darauf oder Strg+0 setzt sie zurück.
- **Ausgeblendete Sequenzen: drei Stufen statt Schalter.** Die Einstellung unter Sequenzen heißt jetzt „Ausgeblendete Sequenzen“ und bietet „Nicht anzeigen“, „Beim Start anzeigen“ und „Immer anzeigen“. Bei „Immer anzeigen“ bleiben die roten Sequenzen (mit nicht zugeordneten Call-Texten) dauerhaft in der Liste, auch nach einem Filter-, Tag- oder Programmwechsel. Die Tanzprogramm-Wahl filtert dabei die übrigen Sequenzen weiter, Limit und „Nur“ lassen die roten stehen, „Enthält“, Typ und Tags gelten auch für sie. Die Statuszeile zeigt dann „inkl. ausgeblendeter“. Per Rechtsklick lassen sich die roten bis zum nächsten Start aus- und wieder einblenden. Ein bisher eingeschalteter Schalter wird als „Beim Start anzeigen“ übernommen.

### Fehlerbehebungen
- **„Ausgeblendete Sequenzen beim Start anzeigen“ wirkt wieder.** Setzte eine Regel mit „App Started“ den Sequenz-Typ oder einen anderen Filter, waren die ausgeblendeten Sequenzen gleich nach dem Start wieder verschwunden. Jetzt beendet erst der erste Filter- oder Programmwechsel danach das Einblenden.
- **Lesebalken bleibt beim Textsprung im Fenster.** Mit „Textsprung timen“ scrollen die Lyrics schon vor dem Abschnittswechsel zum nächsten Abschnitt. War der Rest des alten Abschnitts länger als der Platz über der Leseposition, rutschten Lesebalken und Countdown oben aus dem Fenster, und der Text, der noch zu singen war, war nicht zu sehen. Jetzt scrollt der Textsprung nur so weit, dass der Lesebalken eine Textzeile unter der Oberkante bleibt; den Rest holt er mit dem Abschnittswechsel nach. Ohne Lesebalken gilt dasselbe für die gesungene Zeile. Wo der Rest schon bisher passte, scrollt alles wie gewohnt.
- **Lesebalken wartet am Anfang der nächsten Figur.** Bisher blieb der Lesebalken am Ende einer Figur unten stehen und sprang erst kurz vor der nächsten Figur nach oben; der Countdown lief solange unten. Jetzt gleitet er zurück, sobald er unten ankommt, und wartet samt Countdown am Anfang der nächsten Sequenz, damit man schon lesen kann, was gleich zu callen ist. Außerdem bleibt der Lesebalken auch unten im Fenster: Mit „Textsprung timen“ sprang der Text vor einer Wiederholung manchmal schon nach oben, während der Balken unten noch die letzten Zeilen markierte.

## 2.1.0 — Square Flow & Beats nach CALLERLAB (2026-12-01)

### Fehlerbehebungen
- **Square Flow folgt beim Löschen einer Sequenz.** Nach dem Löschen zeigte das Sequenz-Detail die nächste Sequenz, Square Flow tanzte aber weiter die gelöschte, und deren Beats fehlten im Sequenz-Detail. Jetzt wechseln Square Flow und Dynamic Lyrics mit; nach dem Löschen der letzten Sequenz zeigt Square Flow „keine Sequenz“. Ohne Sequenz ist außerdem der Knopf „Taminations“ gesperrt.
- **Sequenz-Detail bleibt stehen, wenn eine andere Sequenz gelöscht wird.** Wurde im Sequenzen-Fenster eine Sequenz gelöscht, die das Sequenz-Detail gerade nicht zeigte, sprang das Detail trotzdem auf den Nachbarn der gelöschten. Jetzt bleibt die gezeigte Sequenz stehen, nur die Positionsanzeige rückt nach. Werden mehrere Sequenzen auf einmal gelöscht und die gezeigte ist dabei, wechselt das Detail einmal zur nächsten verbliebenen.
- **Sequenz-Detail folgt beim Entfernen von Duplikaten.** Entfernte der Duplikate-Dialog die gerade gezeigte Sequenz, zeigte das Sequenz-Detail sie weiter an. Jetzt wechselt es wie beim Löschen in der Sequenzliste zur nächsten verbliebenen, und Square Flow und Dynamic Lyrics wechseln mit.
- **Sequenz-Detail bleibt nach dem Löschen der letzten Sequenz eines Typs nicht leer.** War ein Typ gefiltert und wurde dessen letzte Sequenz gelöscht, sprang die Sequenzliste auf „Alle“, das Sequenz-Detail blieb aber leer. Jetzt zeigt es die erste Sequenz der Liste.
- **Call-Zeile unter dem Square bleibt nach dem Einschalten sichtbar.** Wurde Square Flow aus- und wieder eingeschaltet, blieb die Zeile mit dem aktuellen Call unter dem Square leer, bis der nächste Call drankam. Jetzt steht sie gleich wieder da.
- **Wirkungslose Einstellung entfernt.** „Filter automatisch auf Tanzprogramm setzen“ unter Sequenzen bewirkte nichts: Die Sequenzliste folgt der Tanzprogramm-Wahl ohnehin immer. Die Einstellung ist aus dem Dialog verschwunden und wird beim Start auch aus der Einstellungsdatei entfernt.
- **Eigene Regeln gehen nicht mehr verloren, wenn das Speichern abbricht.** Bisher konnte ein Absturz oder eine volle Platte beim Speichern die Datei mit den eigenen Regeln beschädigen. Beim nächsten Start fehlten dann alle eigenen Regeln ohne Hinweis, und die nächste Änderung überschrieb die Datei endgültig. Jetzt bleibt beim Abbruch die alte Datei vollständig erhalten. Ist die Datei trotzdem einmal unlesbar, legt Callers Caddy sie als Sicherung beiseite und meldet nach dem Start, wo sie liegt. Eine von Hand im Windows-Editor gespeicherte Datei (UTF-8 mit BOM) gilt dabei nicht als unlesbar und wird normal geladen.
- **Gruppen-Überschriften im Theme „Elegant Gold" wieder lesbar.** Die Überschriften von Gruppenrahmen (z. B. im Einstellungsfenster) standen fast schwarz auf dunklem Grund. Jetzt haben sie die Textfarbe des Themes.
- **Dynamic Lyrics bleibt beim Theme-Wechsel an.** Bisher ging Dynamic Lyrics beim Wechsel des Themes aus, obwohl der Knopf eingeschaltet blieb; die Figurenfenster waren danach leer. Jetzt läuft Dynamic Lyrics nach dem Wechsel weiter.
- **Kein weißer Streifen mehr neben den Reitern.** Neben den Reitern übereinanderliegender Fenster (und in Dialogen mit Reitern) zeigte sich in allen Themes ein weißer Streifen. Dort ist jetzt der Hintergrund des Fensters zu sehen. Selbst angelegte oder kopierte Themes brauchen dafür in ihrer `skin.qss` die Regel `QTabBar { background-color: transparent; }`.
- **Square Flow rechnet bei leerem Sequenzfilter nicht mehr die vorige Sequenz.** Fand der Sequenzfilter nichts, rechnete Square Flow die zuletzt gezeigte Sequenz noch einmal, und im Sequenz-Detail blieben deren Kopfzeile und Warnzeichen stehen. Jetzt ist das Sequenz-Detail leer und zeigt „0 / 0“, wie nach dem Löschen der letzten Sequenz; Löschen, Bearbeiten und +Notiz sind gesperrt, und Square Flow zeigt keine Sequenz.
- **Square Flow rechnet nach einer Änderung im Call-Mapping neu.** Wurde ein Call-Text im Call-Mapping zugeordnet, blieb die Zeile, an der Square Flow abgebrochen hatte, rot, bis man die Sequenz wechselte. Jetzt rechnet Square Flow die gezeigte Sequenz gleich neu, auch nach einem Mapping-Import oder einer Änderung im Editor.
- **Lizenzhinweis zur Choreo-Engine.** Die mitgelieferte Choreo-Engine von Taminations steht unter GPL v3. Der Hinweis dazu steht jetzt in `THIRD_PARTY.txt`.
### Verbesserungen
- **Auch nach Änderungen an Sequenzen flüssig.** Nach einem Import, dem Bearbeiten oder Löschen von Sequenzen und nach einem Programm-Abgleich bereitet Callers Caddy die Daten für den Programmwechsel erneut im Hintergrund vor. Damit beginnt es nie, während Musik läuft. Das dauert nach der Änderung etwa zehn Sekunden; danach ist auch der erste Programmwechsel flüssig.
- **Tanzprogramm wechseln ohne Stocken.** Wer im Sequenzfenster während der Wiedergabe das Tanzprogramm umstellt, wartet auf schwachen Rechnern nicht mehr bis zu zwei Sekunden. Callers Caddy bereitet die Daten dafür kurz nach dem Start im Hintergrund vor und liest das Sequenz-Detail nach dem Wechsel nach und nach. Muss Square Flow eine neue Sequenz erst berechnen, beginnt es damit kurz nach dem Wechsel. Wer mehrmals schnell hintereinander wechselt, löst nur noch die Berechnung für die zuletzt gezeigte Sequenz aus.
- **Einstellungen lassen sich durchsuchen.** Links im Einstellungsfenster steht jetzt eine Liste aller Bereiche mit Icons; ein Klick springt zum Bereich. Darüber liegt ein Suchfeld (Strg+F): Beim Tippen bleiben nur die Einstellungen stehen, deren Name oder Erklärung passt, in der eingestellten Sprache. Wer den Namen eines Bereichs tippt, sieht den ganzen Bereich. Esc leert die Suche.
- **Neu: Square Flow zeigt die Sequenz als tanzenden Square.** Das neue Fenster tanzt die Sequenz aus dem Sequenz-Detail mit acht Tänzern vor und prüft dabei, ob sie korrekt auflöst. Gerechnet wird mit der Choreo-Engine von Taminations, die Callers Caddy mitbringt; Internet braucht es dafür nicht. Square Flow ist zunächst aus und wird unter Einstellungen › Square Flow eingeschaltet; ausgeschaltet rechnet Callers Caddy nichts dafür. Mit den Tasten am Square geht es Call für Call vor und zurück oder durchgehend. Für schwache Rechner lässt sich die Bildrate senken oder ein Sparmodus wählen, der nur die Stellung nach jedem Call zeigt. Im Singing Call tanzt Square Flow hinter dem Lesebalken her, sofern Dynamic Lyrics aktiv ist; der Versatz in Beats ist einstellbar und lässt Zeit zum Ansagen und Verstehen. Bekannte Sequenzen erscheinen ohne erneute Berechnung, der Sequenzwechsel läuft flüssiger.
- **Sequenz-Detail zeigt die Beats nach CALLERLAB und warnt bei Problemen.** Hinter jedem Call steht, wie viele Beats er nach den CALLERLAB-Timing-Charts dauert, oben die Summe; dafür braucht es Square Flow nicht. Bei Singing Calls zeigt eine Ampel, ob die Figur in 64 Beats passt: grün bis 64, gelb bis 68, rot darüber, grau, wenn ein Call ohne Timing die Summe offen lässt. Per Rechtsklick ins Sequenz-Detail stehen Programm und Beats hinter oder unter dem Call oder werden ausgeblendet. Hängt die Dauer eines Calls vom Weg ab, steht mit eingeschaltetem Square Flow dessen Wert daneben („SF“), und die Summe rechnet damit; weicht Square Flow bei einem festen Call um 2 Beats oder mehr ab, steht dort ein ⚠. Kann Taminations eine Zeile nicht lesen oder stehen die Paare am Ende nicht richtig, erscheint ein ⚠. Ein Klick darauf nennt die Zeile, die Ursache und einen Vorschlag, wie man sie eindeutig schreibt. Mit Internetverbindung öffnet ein Knopf die Sequenz im Browser in Taminations. Die Ergebnisse werden gespeichert, damit dieselbe Sequenz nicht jedes Mal neu berechnet wird.
- **Square Flow in den Farben des Pilot Square.** Auf Wunsch zeigt Square Flow die Tänzer in den Farben aus dem Pilot Square und mit ihren Namen. Ein Doppelklick auf einen Tänzer in Square Flow öffnet einen Dialog, in dem sich Name und Farbe ändern lassen.
- **Call-Mapping schließt ohne Stocken.** Nach „OK“ im Call-Mapping rechnet Callers Caddy nur noch die Sequenzen neu, die einen geänderten Call-Text enthalten, statt alle. Sequenzliste und Sequenz-Detail zeigen den neuen Stand sofort. Bei einzelnen Änderungen gibt es auch während der Wiedergabe keine spürbare Pause; betrifft eine Änderung sehr häufige Call-Texte, kann eine kurze Pause bleiben. Dasselbe gilt für „Optimieren“.
- **Einheitlicher Name „Heutiges Tempo“.** Der Tooltip am Tempo-Regler für alle Songs sprach noch von „Session-Tempo“. Er heißt jetzt wie die Beschriftung daneben „Heutiges Tempo“ (englisch „Today's Tempo“).

## Ältere Versionen

- [2.0.x](docs/changelog/2.0.md)
- [0.160–0.169](docs/changelog/0.160-0.169.md)
- [0.150–0.159](docs/changelog/0.150-0.159.md)
- [0.140–0.149](docs/changelog/0.140-0.149.md)
- [0.130–0.139](docs/changelog/0.130-0.139.md)
- [0.120–0.129](docs/changelog/0.120-0.129.md)
- [0.110–0.119](docs/changelog/0.110-0.119.md)
- [0.100–0.109](docs/changelog/0.100-0.109.md)
- [0.90–0.99](docs/changelog/0.90-0.99.md)
- [0.80–0.89](docs/changelog/0.80-0.89.md)
- [0.70–0.79](docs/changelog/0.70-0.79.md)
- [0.60–0.69](docs/changelog/0.60-0.69.md)
- [0.50–0.59](docs/changelog/0.50-0.59.md)
- [0.40–0.49](docs/changelog/0.40-0.49.md)
- [0.30–0.39](docs/changelog/0.30-0.39.md)
- [0.20–0.29](docs/changelog/0.20-0.29.md)
- [0.10–0.19](docs/changelog/0.10-0.19.md)
- [0.00–0.09](docs/changelog/0.00-0.09.md)
