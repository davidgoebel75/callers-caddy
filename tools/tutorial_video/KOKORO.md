# Kokoro als Stimme für Tutorial-Videos

Kokoro ist ein offenes Sprachmodell, das lokal auf dem eigenen Rechner läuft, ohne Konto, Schlüssel und Online-Dienst. Englisch spricht `am_michael` (Kokoro-82M), Deutsch `thorsten` (Thorsten-Voice/Kokoro, Kokoro auf dem Thorsten-Datensatz nachtrainiert). Englische Begriffe in deutschen Sätzen spricht das Werkzeug per Lautschrift aus `DE_PHONEMES` (`make_video.py`) englisch, der Rest bleibt deutsch. Untertitel und Szenarien ändern sich nicht.

## Einrichten (einmal, etwa 10 Minuten)

Kokoro braucht torch und bekommt ein eigenes venv, damit das venv der App schlank bleibt. Das Werkzeug sucht es neben dem Klon (`..\venv-kokoro`), ein anderer Ort geht über die Umgebungsvariable `CC_KOKORO_PYTHON` (Pfad zu dessen `python.exe`).

```powershell
py -3.12 -m venv ..\venv-kokoro
..\venv-kokoro\Scripts\python.exe -m pip install torch --index-url https://download.pytorch.org/whl/cpu
..\venv-kokoro\Scripts\python.exe -m pip install huggingface_hub soundfile numpy "misaki[en,de] @ git+https://github.com/semidark/misaki.git@6d252a2e02f3b030f22f56686f1a73786c16ffc8" "git+https://github.com/semidark/kokoro.git"
```

Die deutsche Stimme braucht die Forks von semidark, misaki genau auf diesem Commit (so steht es in der Model Card von Thorsten-Voice/Kokoro). Beim ersten Sprechen lädt Kokoro die Modelle von Hugging Face (je etwa 330 MB) und misaki ein englisches Sprachmodell (13 MB). Eine Grafikkarte ist nicht nötig. espeak-ng kommt als Python-Paket mit.

## Drehen

```powershell
python tools/tutorial_video/make_video.py clock --lang de --size 1600x900 --app-dir <Ordner>
```

`<Ordner>` braucht nur `skins/` (aus `src/skins`); fehlen INI und Datenbank, legt die App sie an, und das Werkzeug löscht sie danach wieder (leere Unterordner und eine Sicherungskopie der Datenbank bleiben liegen, am besten einen Wegwerf-Ordner nehmen). Während der Aufnahme gehören Maus und Bildschirmbereich dem Skript.

Spricht die Stimme einen englischen Begriff falsch: Lautschrift in `DE_PHONEMES` ergänzen oder nachschärfen. Nur die betroffenen Sätze werden neu gesprochen (`out/clips/`).

**Japanisch:** Die japanischen Kokoro-Stimmen sind schwach, einige stehen zusätzlich unter CC BY. Bis das geklärt ist, gibt es Japanisch nur mit `--tts edge`, und das nur zum Ausprobieren (siehe unten).

## Lizenzen (Stand 2026-12-02, keine Rechtsberatung)

- **Kokoro-82M** (Modell und Stimmen, [Hugging Face](https://huggingface.co/hexgrad/Kokoro-82M)): Apache 2.0.
- **Thorsten-Voice/Kokoro** ([Hugging Face](https://huggingface.co/Thorsten-Voice/Kokoro)): Modell und Stimme Apache 2.0, Datensatz CC0.
- **Erzeugtes Audio:** frei nutzbar, auch in veröffentlichten Videos.
- **espeak-ng** (Lautschrift im Hintergrund): GPL. Betrifft nur das Werkzeug, nicht das erzeugte Audio, und das Werkzeug wird nicht ausgeliefert.
- **Offenlegung:** Keine Lizenzpflicht. Trotzdem in die Videobeschreibung: „Die Stimme in diesem Video ist computergeneriert.“ EU AI Act Art. 50 (seit 2. August 2026) verlangt die Offenlegung von Nutzern nur bei Deepfakes; eine allgemeine Computerstimme fällt nach unserer Lesart wahrscheinlich nicht darunter ([Art. 50](https://artificialintelligenceact.eu/article/50/)). Mit dem Hinweis sind wir auf der sicheren Seite.
- **YouTube:** Die Angabe „veränderte oder synthetische Inhalte“ zielt auf realistisch wirkende Inhalte, etwa echte Personen, die etwas nicht gesagt haben ([Hilfe](https://support.google.com/youtube/answer/14328491?hl=en-GB)). Eine Computerstimme über echten Bildschirmaufnahmen nennt die Seite nicht; wir halten die Angabe für nicht nötig.
- **Edge-TTS (`--tts edge`):** Die Bibliothek ist frei ([GitHub](https://github.com/rany2/edge-tts)), gibt aber keine Rechte am Microsoft-Dienst dahinter, und die Sprechtexte gehen an Microsoft. Für veröffentlichte Videos würden wir es nicht nutzen.
- **Musik:** Nur Songs mit Erlaubnis des Labels zeigen. Der Song in `first-steps/` ist laut Changelog „freundlicherweise zur Verfügung gestellt“; ob das auch veröffentlichte Videos umfasst, sollte vor dem Upload feststehen. Szenarien ohne Song sind unkritisch, sonst `MUSIC = False`.

## Alternative: Azure Speech

Azure Speech war vor Kokoro eingebaut (PR #217, Commits bis `84e3a82`): gleiche Microsoft-Stimmen wie Edge-TTS, englische Begriffe per SSML. Für veröffentlichte Videos nur mit dem bezahlten Tarif S0, laut Product Terms (Microsoft Customer Agreement, gelesen am 2026-12-01): „For Customers of the paid tier TTS Service only, Customer may use the audio output of prebuilt neural voices generated using the TTS Service, including for commercial purposes.“ Kosten etwa 3 bis 6 Cent je Video. Braucht ein Azure-Konto mit Kreditkarte und einen Schlüssel. Wiederherstellen bei Bedarf aus dem Commit `84e3a82`.
