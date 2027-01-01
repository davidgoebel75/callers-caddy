# Callers Caddy — Changelog

Versionierung ab dem Launch: `Major.Minor.Patch`, z. B. `2.0.16`.
Major nur bei großen Umbauten, Minor bei großen neuen Funktionen, Patch bei kleinen Funktionen und Fehlerbehebungen.
`0.XX` war die Prototyp-Phase (bis 0.162). Die Versionen 1.xx gehören zur alten Version.

---

## (Unreleased — seit 2.2.2)

### Verbesserungen
- **Migration aus SqView ohne Testwarnung.** Statt der Warnung zeigt das Migrationsprogramm jetzt, was übernommen wird, und empfiehlt, nach dem Umzug die wichtigsten Songs durchzusehen und SqView so lange zu behalten. Dazu kommt die Empfehlung, die alten Daten vorher zu sichern. Die Rückfrage vor dem Start sagt außerdem, dass du im nächsten Schritt wählst, ob die Musik kopiert oder nur verknüpft wird.
- **Eigene Skins können die Titelleiste der Widgets gestalten.** Mit `"dock_titlebar": "on"` unter `colors` in der `skin.json` bekommen angedockte Widgets eine eigene Titelleiste, auf Wunsch mit eigener Farbe je Widget und eigener Form als SVG-Datei. Herausgezogene Widgets behalten den normalen Windows-Rahmen. Die mitgelieferten Skins sehen aus wie bisher.
- **Eigene Skins können Schriften mitbringen.** Schriftdateien (`.ttf`, `.otf`) in den Unterordner `fonts` des Skins legen und in der `skin.qss` mit ihrem Namen verwenden. Auch die Rundung der Abschnittsknöpfe im Player und im Loop Finder lässt sich im Skin festlegen (`section_radius` unter `colors` in der `skin.json`). Die mitgelieferten Skins sehen aus wie bisher.

### Fehlerbehebungen
- **Migrationsprogramm durchgängig übersetzt.** Der Hinweis auf den fehlenden Musik-Ordner und die Zahl der Songs mit Vocal-Version erschienen auch auf Englisch und Japanisch auf Deutsch.
- **Loop-Zeiten auf dunklen Themes besser lesbar.** „Loop-In“ und „Loop-Out“ standen in festem Dunkelgrün und Rot; die Farben richten sich jetzt nach der Helligkeit des Themes.
- **Icons im Theme „Winter is coming“ gut lesbar.** Auf Knöpfen und an den Pfeilen von Auswahl- und Zahlenfeldern waren sie hell auf hellem Grund. Ausgeschaltete Umschalter im Lyrics-Fenster, etwa Stift und Spiegeln, sind auch in den anderen Themes besser zu erkennen.
- **Icons passen sich beim Theme-Wechsel sofort an.** Im Lyrics- und im Sequenzen-Fenster behielten sie bis zum Neustart die Farben des alten Themes und waren dann teils kaum zu sehen.
- **Zu lange Spaltenüberschriften in der Sequenzliste enden mit „…“.** Bisher waren sie links und rechts abgeschnitten, zum Beispiel „Schwierigkeit“.
- **Geteilte Historie bleibt über mehrere Lokationen zusammen.** Teilte A die Historie mit B und danach B mit C, verlor A die gemeinsame Historie, und neue Einträge von A fehlten bei B und C. Jetzt gehören alle drei zusammen. Schon betroffene Lokationen repariert Callers Caddy beim Start.
- **Historie teilen klappt auch nach dem Löschen von Lokationen und Songs.** War deren Historie behalten worden, brach das Teilen mit einem Fehler ab, und „zuletzt gespielt“ war danach leer. Leere Angaben füllt Callers Caddy beim ersten Start wieder auf.
- **Limit-Filter der Sequenzen stimmt nach einem Update der Figuren-Daten.** Änderte ein Update die Teaching-Order von Figuren, blieb die gespeicherte Einstufung der Sequenzen auf dem alten Stand. Sie wird jetzt beim ersten Start danach neu berechnet.
- **Vorhören zählt nirgends mehr als gespielter Song.** Nach dem Vorhören im ZIP-Import, im Sync-Modus der Lyrics und nach Beat Snap erscheint kein Feedback-Dialog mehr, und Auto-Advance springt nicht mehr weiter. Wechselst du während des Vorhörens im Loop Finder den Song, kommt der neue Song wieder in die Historie.
- **Play während des Vorhörens startet den Song richtig.** Drückst du im Player Play, während du im Player oder im Loop Finder vorhörst, zählt das jetzt als normaler Songstart, auch wenn das Vorhören pausiert ist: Der Song beginnt von vorne, kommt in die Historie, und die Rules laufen wie gewohnt. Bisher galt er bis zum Ende als vorgehört. Ein Doppelklick auf einen Sprung-Button startet aus dem pausierten Vorhören genauso, aber an der Sprungstelle.
- **ZIP-Import: Beim Umsortieren verschwindet keine Datei mehr.** Zogst du eine Musik-Datei in der Vorschau an eine andere Stelle, etwa um das Hauptlied festzulegen, fehlte sie danach in der Liste und wurde nicht importiert.
- **Loop Finder schließen stoppt nur noch das eigene Vorhören.** Bisher hielt das Schließen auch einen normal laufenden Song an. Wurde das Vorhören pausiert und dann beendet, blieben außerdem die Rules gesperrt. Ein übernommener Loop bleibt nach dem Vorhören stehen, und nach mehrmaligem Vorhören kommt der ursprüngliche Loop zurück, bei Stop im Player sofort. Endet ein pausiertes Vorhören, beginnt Play danach am Loop-In des Songs und nicht mehr an dem des Vorhörens.
- **Loop-Punkte bleiben beim Vorhören und Übernehmen richtig.** Lag ein Vorschlag des Loop Finders ganz hinter dem Loop des Songs, spielten Vorhören und „Übernehmen“ einen zu früh beginnenden Loop. Lag er ganz davor, war der Loop des Songs nach dem Vorhören verschoben.

## 2.2.2 — Rules, Songliste und ceder.net (2026-12-21)

### Verbesserungen
- **Schriftgröße der Songliste einstellbar.** Strg+Mausrad über der Liste macht die Schrift größer oder kleiner, in Schritten von 10 % zwischen 70 und 200 %; die Zeilen wachsen mit. Strg+0 setzt auf 100 % zurück. Den Wert findest du auch in den Einstellungen unter „Songliste“, er bleibt nach dem Neustart erhalten.
- **Potenzial-Fenster: ein Tab weniger.** Die Suche auf ceder.net sitzt jetzt als Knopf direkt im Tab „Ohne Lyrics“, neben der Suche in der Krabbelkiste. Der eigene Tab „Lyrics ergänzen“ entfällt. Der Knopf erscheint wie bisher nur, wenn die Suche in den Einstellungen eingeschaltet ist.
- **Neue Rules-Action „Go To Playlist Song“.** Springt in der Playlist zum nächsten, vorherigen, ersten oder letzten Song, auf Wunsch mit Markierung des aktuellen Songs als gespielt. Sie lädt den Song nur; zum Abspielen „Play“ dahinter setzen.

### Fehlerbehebungen
- **Actions einer Rule laufen in der angezeigten Reihenfolge.** Bisher wirkten Pitch, Tempo oder Loop nach „Auto-Advance“ noch auf den alten Song, und dessen Tonhöhe oder Tempo wurde dauerhaft verstellt.
- **Songwechsel während der Wiedergabe gilt nicht mehr als Songende.** Er löst kein Auto-Advance, keine Regeln für das Songende und keinen Feedback-Dialog mehr aus.
- **Pfeile zum Blättern in Tab-Leisten sind in allen Themes sichtbar.** Bisher kamen ihre Farben von Windows statt vom Theme.
- **Cue-Sheet-Suche auf ceder.net hängt nicht mehr.** Bisher erschien beim Klick auf die Suche „Callers Caddy läuft bereits“, danach blieb „Suche …“ stehen, und auch das Beenden kam nicht zum Ende. Die Suche startete versehentlich das Programm ein zweites Mal. Der System-Snapshot und das Bundle im Diagnose-Center nutzten denselben Weg und sind mit korrigiert.
- **„Abbrechen“ bei der Cue-Sheet-Suche auf ceder.net verwirft das Ergebnis.** Bisher lief die Suche im Hintergrund weiter, und ein abgebrochener Download konnte beim nächsten gesuchten Song landen. Nach dem Speichern eines Cue Sheets stimmt außerdem die Zahl im Tab „Ohne Lyrics“ sofort.
- **Vorhören und Testläufe heben sich nicht mehr gegenseitig auf.** Liefen zwei davon gleichzeitig, etwa der Sync-Modus der Lyrics und das Vorhören im Loop Finder oder Player, beendete das Ende des einen auch die Sperre des anderen: Der nächste Play im Sync-Modus landete in der Historie, und am Song-Ende konnten Regeln wie Auto-Advance wieder greifen. Schon das Schließen des Loop Finders hob die Sperre des Sync-Modus oder der Wartemusik auf. Jetzt gilt jede Sperre, bis ihr eigener Anlass endet.
- **Beat Snap und „Heute nicht mehr fragen“ wirken auch in abgelösten Fenstern.** War das Loop-Fenster vom Hauptfenster gelöst, löste das Song-Ende bei offenem Beat-Snap-Dialog trotzdem die Regeln aus (etwa Auto-Advance), und der Song kam in die Historie. War das Songdaten-Fenster gelöst, blieb der Haken „Heute nicht mehr fragen“ im Feedback-Dialog ohne Wirkung.

## 2.2.1 — SqView-Migration (2026-12-17)

### Verbesserungen
- **Umstieg von SqView deutlich vollständiger.** Die Migration wurde an kompletten Datenbeständen von Umsteigern überarbeitet. Sie übernimmt jetzt alle Audiodateien und findet verschobene Dateien über den Namen wieder; Varianten eines Songs (etwa mit und ohne Melodie) werden zusammengeführt. Bewertung, Lautstärke, Kommentar und Tempo kommen mit, Marker werden zu Sprungmarken. Lyrics werden aus der SqView-Datenbank und dem Lyrics-Katalog übernommen, Word-, MHT- und PDF-Dateien in HTML umgewandelt, und nur die tatsächlich genutzten Lyrics kopiert. Playlists (M3U) und Markierungen landen als Playlists und Genre in Callers Caddy. Titel aus Dateinamen werden sauberer zerlegt (Label, Nummer, Tracknummer), und ein Absturz bei bestimmten Tonhöhen-Einträgen ist behoben.

### Fehlerbehebungen
- **Seltener Absturz bei laufender Hintergrundarbeit behoben.** Die Speicherbereinigung von Python lief bisher in dem Thread, der gerade Speicher brauchte, etwa beim Diagnose-Test „Externe Last“, beim Import oder in der Audio-Zufuhr. Lag dabei ein nicht mehr benutztes Fenster-Element im Speicher, wurde es dort gelöscht. Räumte die Oberfläche gleichzeitig ein Fenster ab, stürzte die App ab. Jetzt räumt nur noch die Oberfläche selbst auf, einmal pro Sekunde.

## 2.2.0 — Lokations-Gruppen & neues Sequenzen-Fenster (2026-12-11)

### Verbesserungen
- **Lokationen einer Lokations-Gruppe am Player umschalten.** Teilen mehrere Lokationen ihre Historie, etwa „Mainstream“ und „Class“ desselben Clubs, zeigt der Player unter dem Info-Streifen eine eigene Zeile: Je Lokation gibt es einen Button mit ihrem Programm-Code, z. B. „B1“ | „MS“. Haben zwei Lokationen denselben Code oder hat eine Lokation kein Programm, steht dort der Lokationsname. Der Button der aktuellen Lokation ist hervorgehoben. Ein Klick auf einen anderen Button wechselt zu dieser Lokation, samt Tempo, Tanzprogrammen und Planung, wie beim normalen Lokationswechsel. Ein Klick auf den aktiven Button öffnet wie bisher die Tanzprogramm-Wahl, ebenso der Programm-Button im Info-Streifen. So wechselst du bei einer Class am selben Abend oder bei Events mit mehreren Programmen mit einem Klick.
- **Sequenzen-Fenster neu aufgebaut: Filterspalte, Mehrfachauswahl, Typ und Schwierigkeit als Spalten.** Alle Filter stehen jetzt in einer Spalte links. Ihr Kopf zeigt, wie viele Filter aktiv sind; „alle zurücksetzen“ leert sie auf einmal, der Pfeil klappt die Spalte zu. Zugeklappt bleibt eine schmale Leiste mit Trichter und derselben Zahl, ein Klick darauf öffnet die Spalte wieder. Der Zustand bleibt über einen Neustart erhalten. Ist das Fenster schmal, legt sich die ausgeklappte Spalte über die Liste, und die Knöpfe unten rutschen in eine zweite Zeile. Schmaler als die Filterspalte lässt sich das Fenster nicht ziehen, damit nichts abgeschnitten wird. Passt die Spalte nicht in die Höhe, scrollt sie.
  - **Enthält** nimmt mehrere Figuren auf. Jede gewählte Figur steht abgesetzt in einer eigenen Zeile und lässt sich mit × entfernen. Ab zwei Figuren wählst du unter „Sequenz enthält:“, ob **eine davon** oder **alle** vorkommen müssen. Ins Suchfeld tippst du direkt, es schlägt alle Figuren vor, die das Getippte enthalten; der Pfeil öffnet die ganze Liste. Es bietet nur Figuren bis zum gesetzten Limit an.
  - **Schwierigkeit** und **Tags** wählst du mit Haken, auch mehrere; **Typ** wählst du durch Markieren, einen (nochmal klicken = alle). Ein Klick irgendwo in die Zeile genügt. Alle zeigen die Anzahl der Sequenzen unter den übrigen Filtern. Die Listen zeigen nur Werte mit Treffern; ein gewählter Wert bleibt stehen, auch wenn er keine Treffer mehr hat, damit du ihn wieder abwählen kannst. Ohne Tags in der Datenbank steht ein Hinweis da. „zurücksetzen“ neben der Überschrift erscheint, sobald etwas gewählt ist, und leert den Filter.
  - Die Liste zeigt **Typ** und **Schwierigkeit** als eigene Spalten; ein Klick auf die Kopfzeile sortiert danach. Der **Tooltip** einer Sequenz zeigt sie ganz, ein Call je Zeile, nummeriert. Auch Sequenzen mit mehr als 15 Calls erscheinen jetzt vollständig. Per Rechtsklick auf die Kopfzeile blendest du Typ und Schwierigkeit aus; das bleibt über einen Neustart erhalten.
  - **Freitext** zwischen Tags und Typ sucht im Wortlaut der Calls: Getippt wird ein Teilwort, Groß- und Kleinschreibung egal, z. B. „heads square“. So findest du auch Formulierungen und Zeilen, die keiner Figur zugeordnet sind. Die Liste lädt nach einer kurzen Tipppause neu.
  - **+Notiz**, **→ Filter** und **Löschen** stehen zusammen unten. +Notiz und Löschen wirken auf die markierten Sequenzen und zeigen, wie viele markiert sind. „→ Filter“ übernimmt den ganzen Filter in die Notiz (Enthält mit „alle“, Limit, „Nur höchstes Programm“, Typ, Schwierigkeit, Tags, Freitext) und öffnet die Notizen, falls sie noch zu sind. Ein Klick auf die Notiz setzt genau diesen Filter, egal was vorher gewählt war.
  - **Ausgeblendete Sequenzen**, per Rechtsklick eingeblendet, bleiben jetzt beim Filterwechsel stehen, bis du sie per Rechtsklick wieder ausblendest oder das Tanzprogramm wechselst.
  - Die Zoom-Knöpfe sind weg; gezoomt wird wie bisher mit Strg+Mausrad. Unten neben den Aktionen wählst du die Schriftgröße in 25-%-Stufen; Strg+Mausrad springt in denselben Stufen, Strg+0 setzt auf 100 % zurück.
- **Sequenzen-Fenster: Listenspalten frei wählbar.** Per Rechtsklick auf die Kopfzeile hakst du an, welche Spalten die Liste zeigt. Neu dabei sind **Programm** und **Höchste Figur** der Sequenz (mit ihrer Nummer im Programm, z. B. „38 Swing Thru“), die **Anzahl Calls** (Endmarken wie „(Zero Line)“ zählen mit), die **Tags** und die **Beats** nach CALLERLAB wie in der Kopfzeile des Sequenz-Details, bei Singing Calls mit Ampelpunkt. Die Spalten lassen sich per Ziehen umsortieren, und ein Klick auf die Kopfzeile sortiert nach ihnen (außer nach Beats). Auswahl, Reihenfolge und Breiten bleiben über einen Neustart erhalten; „Spalten zurücksetzen“ im selben Menü stellt den Ausgangszustand wieder her (Sequenz, Typ, Schwierigkeit). Beats werden nur gerechnet, solange ihre Spalte sichtbar ist.
- **Filterspalte beim Start: wie zuletzt, geöffnet oder geschlossen.** Neue Einstellung unter Sequenzen. Standard ist „Wie zuletzt“, dann bleibt alles wie bisher. Mit „Geöffnet“ oder „Geschlossen“ startet das Sequenzen-Fenster immer so, egal wie die Spalte beim Beenden stand; auf- und zuklappen kannst du sie weiter jederzeit. Die Änderung wirkt ab dem nächsten Start.
- **„Nur“ heißt jetzt „Nur höchstes Programm“.** Der Haken neben dem Limit sagt damit, worauf er sich bezieht.
- **Ausgeblendete Sequenzen: drei Stufen statt Schalter.** Die Einstellung unter Sequenzen heißt jetzt „Ausgeblendete Sequenzen“ und bietet „Nicht anzeigen“, „Beim Start anzeigen“ und „Immer anzeigen“. Bei „Immer anzeigen“ bleiben die roten Sequenzen (mit nicht zugeordneten Call-Texten) dauerhaft in der Liste, auch nach einem Filter-, Tag- oder Programmwechsel. Die Tanzprogramm-Wahl filtert dabei die übrigen Sequenzen weiter, Limit und „Nur“ lassen die roten stehen, „Enthält“, Typ und Tags gelten auch für sie. Die Statuszeile zeigt dann „inkl. ausgeblendeter“. Per Rechtsklick lassen sich die roten bis zum nächsten Start aus- und wieder einblenden. Ein bisher eingeschalteter Schalter wird als „Beim Start anzeigen“ übernommen.
- **Lesebalken timen.** Neue Einstellung unter Lyrics, neben „Textsprung timen“ und „Texttausch timen“: Sie verschiebt den Lesebalken zeitlich, negativ = früher. So kann der Balken als Vorlese-Hilfe auf dem Text liegen, der als Nächstes zu callen ist; mit dem gleichen Wert wie bei „Textsprung timen“ steht er immer auf der Leseposition. Der Countdown zählt weiter bis zum echten Abschnittswechsel, und der Balken bleibt auch verschoben im Fenster. Standard ist 0, dann bleibt alles wie bisher. Square Flow folgt weiter dem gesungenen Text.
- **Sequenzen direkt im Sequenzen-Fenster anlegen und bearbeiten.** Unten vor „Löschen“ stehen die Knöpfe „Neu“ (mit Plus) und „Bearbeiten“ (mit Stift); per Rechtsklick in der Liste gibt es „Neue Sequenz anlegen“ und „Diese Sequenz bearbeiten“, „Neue Sequenz anlegen“ auch auf einer leeren Stelle oder in einer leeren Liste. Bearbeiten geht, wenn genau eine Sequenz markiert ist. Nach dem Speichern bleibt die bearbeitete Sequenz markiert; bisher sprang das Sequenz-Detail auf die erste Sequenz der Liste.
- **Sequenz-Editor: klarere Rückfrage zur Zuordnung und Hinweis auf ausgeblendete Sequenzen.** Die Rückfrage beim Speichern sagt jetzt, dass dein Text genau so bleibt und nur festgelegt wird, welche Figuren mit der Zeile gemeint sind. Hat eine gespeicherte Sequenz Zeilen ohne Zuordnung, nennt die Meldung nach dem Speichern diese Zeilen und sagt, wie du die Sequenz in der Liste siehst. Bisher hieß es nur „Sequenz gespeichert.“, und die Sequenz war nach dem nächsten Filterwechsel scheinbar verschwunden. Die Prüfung auf Duplikate sagt dazu, wenn die gefundene Sequenz ausgeblendet ist.

### Fehlerbehebungen
- **Pfeil und Trichter der Filterspalte in allen Themes gut sichtbar.** In den hellen Themes Win11 und Light war der Pfeil zum Einklappen der Filterspalte weiß auf hellem Grund, in Elegant dunkel auf dunklem Grund, also kaum zu sehen; dasselbe galt für den Trichter der zugeklappten Leiste. Beide haben jetzt die Textfarbe des Themes. Außerdem sind die Links „alle zurücksetzen“ und „zurücksetzen“ in den Themes Default und Light etwas kräftiger und damit besser lesbar.
- **Dialoge räumen beim Schließen hinter sich auf.** Alle Fenster und Rückfragen, etwa Einstellungen, Import, Feedback, Lokation, Call-Mapping, Abendplaner, Lyrics oder Songdaten, blieben nach dem Schließen unsichtbar im Speicher liegen und sammelten sich mit jedem Öffnen an. Das konnte wie beim Sequenz-Editor nach einiger Zeit zu einem Absturz führen. Jetzt werden sie beim Schließen abgeräumt.
- **Diagnose-Center schließen, während Test F läuft.** Wer das Diagnose-Center bei laufendem Test „Externe Last“ schloss, riss die App mit, spätestens beim Beenden. Jetzt bricht der Test ab und läuft im Hintergrund aus.
- **Kein Absturz mehr nach mehrmaligem Bearbeiten von Sequenzen.** Wurde der Sequenz-Editor mehrmals hintereinander geöffnet und wieder geschlossen, beendete sich Callers Caddy nach einigen Malen ohne Meldung, oft erst beim nächsten Klick, etwa beim Filtern der Sequenzliste. Jetzt räumt der Editor beim Schließen hinter sich auf.
- **„Ausgeblendete Sequenzen beim Start anzeigen“ wirkt wieder.** Setzte eine Regel mit „App Started“ den Sequenz-Typ oder einen anderen Filter, waren die ausgeblendeten Sequenzen gleich nach dem Start wieder verschwunden. Jetzt beendet erst der erste Filter- oder Programmwechsel danach das Einblenden.
- **Lesebalken bleibt beim Textsprung im Fenster.** Mit „Textsprung timen“ scrollen die Lyrics schon vor dem Abschnittswechsel zum nächsten Abschnitt. War der Rest des alten Abschnitts länger als der Platz über der Leseposition, rutschten Lesebalken und Countdown oben aus dem Fenster, und der Text, der noch zu singen war, war nicht zu sehen. Jetzt scrollt der Textsprung nur so weit, dass der Lesebalken eine Textzeile unter der Oberkante bleibt; den Rest holt er mit dem Abschnittswechsel nach. Ohne Lesebalken gilt dasselbe für die gesungene Zeile. Wo der Rest schon bisher passte, scrollt alles wie gewohnt.
- **Lesebalken wartet am Anfang der nächsten Figur.** Bisher blieb der Lesebalken am Ende einer Figur unten stehen und sprang erst kurz vor der nächsten Figur nach oben; der Countdown lief solange unten. Jetzt gleitet er zurück, sobald er unten ankommt, und wartet samt Countdown am Anfang der nächsten Sequenz, damit man schon lesen kann, was gleich zu callen ist. Außerdem bleibt der Lesebalken auch unten im Fenster: Mit „Textsprung timen“ sprang der Text vor einer Wiederholung manchmal schon nach oben, während der Balken unten noch die letzten Zeilen markierte.

## Ältere Versionen

- [2.1.x](docs/changelog/2.1.md)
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
