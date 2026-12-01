# Azure Speech als Stimme für Tutorial-Videos

Edge-TTS spricht englische Begriffe in deutschen Sätzen deutsch aus („Kellers Cäddie“). Azure Speech hat dieselben Stimmen, nimmt aber SSML an. Das Werkzeug zeichnet die Begriffe aus `EN_TERMS` (`make_video.py`) englisch aus, der Rest bleibt deutsch. Untertitel und Szenarien ändern sich nicht.

## Einrichten (einmal, etwa 10 Minuten)

1. Auf [portal.azure.com](https://portal.azure.com) anmelden. Ohne Azure-Abo braucht es ein Konto mit Kreditkarte.
2. **Ressource erstellen**, nach „Speech“ suchen, **Speech Service** anlegen:
   - Ressourcengruppe: neu, z. B. `callers-caddy-tts`
   - Region: **West Europe**
   - Netzwerk: alle Netzwerke (geschützt ist der Zugang durch den Schlüssel)
   - Tarif: **Free F0** zum Ausprobieren, **Standard S0** für Videos, die veröffentlicht werden (siehe unten)
3. Unter **Schlüssel und Endpunkt** Schlüssel 1 und die Region in die Datei `.azure_speech.txt` im Benutzerordner (`C:\Users\<Name>\`) schreiben: Zeile 1 Schlüssel, Zeile 2 Region (`westeurope`).

Der Schlüssel gehört nie ins Repo, in einen Chat oder in ein Issue. Ist er doch einmal öffentlich geworden, im Portal unter „Schlüssel und Endpunkt“ neu erzeugen.

## Drehen

```
python tools/tutorial_video/make_video.py clock --lang de --tts azure --size 1600x900 --app-dir <Ordner>
```

`<Ordner>` braucht nur `skins/` (aus `src/skins`); fehlen INI und Datenbank, legt die App sie an, und das Werkzeug löscht sie danach wieder (leere Unterordner und eine Sicherungskopie der Datenbank bleiben liegen, am besten einen Wegwerf-Ordner nehmen). Während der Aufnahme gehören Maus und Bildschirmbereich dem Skript. Ohne `--tts azure` bleibt alles wie bisher (Edge-TTS).

Spricht die Stimme einen weiteren Begriff falsch: in `EN_TERMS` ergänzen. Nur die betroffenen Sätze werden neu geholt.

## Kosten

Ein deutsches Video hat etwa 600 bis 1400 Zeichen (`clock` 614, `player` 1351). Abgerechnet wird das SSML; welcher Teil der Auszeichnungen zählt, haben wir nicht geprüft. S0 kostet laut Preisliste für West Europe 13,47 € je 1 Mio. Zeichen (Stand 2026-12-01). Selbst wenn das ganze SSML zählt (`clock` 2352, `player` 4625 Zeichen), sind das höchstens etwa 3 bis 6 Cent je Video. F0 ist bis 0,5 Mio. Zeichen im Monat kostenlos und auf wenige Anfragen pro Minute begrenzt, das Werkzeug wartet dann.

## Lizenzfragen (Stand 2026-12-01, keine Rechtsberatung)

- **Edge-TTS:** Die Bibliothek ist frei ([GitHub](https://github.com/rany2/edge-tts)), gibt aber keine Rechte am Microsoft-Dienst dahinter. Microsoft bietet dafür keine Lizenz für Veröffentlichungen an, die wir gefunden hätten. Für veröffentlichte Videos würden wir es nicht nutzen.
- **Azure, Tarif:** Die Product Terms für das Microsoft Customer Agreement ([Seite](https://www.microsoft.com/licensing/terms/productoffering/MicrosoftAzure/MCA), gelesen am 2026-12-01, Abschnitt „Foundry Tools and Content Safety“, „Text-to-Speech (TTS) Services“) sagen: „For Customers of the paid tier TTS Service only, Customer may use the audio output of prebuilt neural voices generated using the TTS Service, including for commercial purposes.“ Also: **F0 nur zum Ausprobieren, für alles Veröffentlichte S0.** Das gilt auch für ein kostenloses Projekt, denn der Satz knüpft am Tarif an und nicht am Zweck. Wird auf S0 umgestellt, die Sprachaufnahmen neu erzeugen (`out/clips/` leeren); Aufnahmen aus F0 würden wir nicht veröffentlichen.
- **Azure, weitere Bedingungen (ebenda):** Wir brauchen die Rechte an den eingereichten Texten (unsere eigenen Sprechtexte). Die Ausgabe darf nicht dazu dienen, ein ähnliches oder konkurrierendes Produkt zu entwickeln oder zu trainieren. Wem die Ausgabe gehört, steht dort nicht, nur dass wir sie nutzen dürfen.
- **Azure, Vertragsart:** Der Text gilt für das Microsoft Customer Agreement. Welche Vertragsart das eigene Konto hat, steht im Portal unter „Kostenverwaltung + Abrechnung“, Eigenschaften.
- **Azure, Offenlegung:** Der [Verhaltenskodex](https://learn.microsoft.com/en-us/legal/ai-code-of-conduct) verlangt, die künstliche Erzeugung offenzulegen, ausdrücklich auch die synthetische Natur von Stimmen. Vorschlag für die Videobeschreibung: „Die Stimme in diesem Video ist computergeneriert (Azure AI Speech).“
- **Azure, Daten:** Bei der Echtzeit-Schnittstelle, die das Werkzeug benutzt, speichert Microsoft laut [Datenschutzseite](https://learn.microsoft.com/en-us/legal/cognitive-services/speech-service/text-to-speech/data-privacy-security) weder Text noch Ton.
- **EU AI Act:** Art. 50 gilt seit 2. August 2026. Die Kennzeichnung in maschinenlesbarer Form trifft den Anbieter (Microsoft). Die Offenlegungspflicht für Nutzer betrifft Deepfakes; eine allgemeine Computerstimme fällt nach unserer Lesart wahrscheinlich nicht darunter, abschließend geklärt ist das nicht ([Art. 50](https://artificialintelligenceact.eu/article/50/)). Mit dem Hinweis in der Beschreibung sind wir auf der sicheren Seite.
- **YouTube:** Die Angabe „veränderte oder synthetische Inhalte“ zielt auf realistisch wirkende Inhalte, etwa echte Personen, die etwas nicht gesagt haben ([Hilfe](https://support.google.com/youtube/answer/14328491?hl=en-GB)). Eine Standardstimme über echten Bildschirmaufnahmen nennt die Seite nicht; wir halten die Angabe für nicht nötig.
- **Musik:** Nur Songs mit Erlaubnis des Labels zeigen. Der Song in `first-steps/` ist laut Changelog „freundlicherweise zur Verfügung gestellt“; ob das auch veröffentlichte Videos umfasst, sollte vor dem Upload feststehen. Szenarien ohne Song sind unkritisch, sonst `MUSIC = False`.
