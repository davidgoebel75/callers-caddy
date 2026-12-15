"""Tutorial location_group: Lokations-Gruppe im Player (intern#309, PR #238).

Ablauf: Zeile mit je einem Button pro Lokation zeigen, Song laden (ohne
Play) und Mainstream-Tempo zeigen, per Klick auf "PL2026" nach Plus wechseln
(BPM und Sequenzliste ziehen nach), per "MS2026" zurueck, auf den aktiven
Button zeigen (oeffnet den Programm-Picker, wird nicht geklickt), geteilte
Historie.

Braucht im Demo-Ordner (Drehbuch tutorial-videos/location_group/drehbuch.md):
- "Club X Mainstream": Programm MS2026, tempo_mode bpm, Ziel-BPM 128
- "Club X Plus": Programme MS2026 + PL2026 (nur PL2026 reicht nicht: die
  Sequenzbaender kommen aus den Programmen der Lokation, dann zeigt die
  Liste nur 4 Sequenzen), Ziel-BPM 126, shared_history_with = id von
  "Club X Mainstream"
- Song "Electro Blues" (YRR 049) in music/. Keine Musik: der Song wird nur
  geladen, nicht abgespielt (David, 14.12.).

Nur Englisch: say hat nur "en", --lang de bricht ab. Gedreht wird bewusst
nur Englisch (Standard fuer Tutorials).

Benutzt private Namen aus src/player_widget.py: PlayerWidget._group_row,
_group_buttons (nach jedem Wechsel neu gebaut, Reihenfolge nach
Lokationsname, Beschriftung = Programm-Code), und aus src/songdata_widget.py:
SongListWidget._filter_bar.edit_search. Werden sie umbenannt, bricht das Szenario
(erst beim Dreh).
"""

LAYOUT = None
SKIN = "win11"

MAINSTREAM = "Club X Mainstream"
SONGS = "song_list.table"
SONG_QUERY = "YRR 049"                  # Electro Blues, mit Loop-Marken
GROUP_ROW = "player._group_row"
BPM = "player.label_bpm"
GROUP_BTN = "location_group_btn"         # zur Laufzeit registriert
PLUS_LABEL = "PL2026"
MS_LABEL = "MS2026"


def SETUP(a):
    win = a.win
    a.hide_dock("dock_notes")
    # Mit Lokation aus der Gruppe erscheint die Button-Zeile im Player.
    win.session.set_location(next(
        l for l in win.db.get_all_locations() if l.name == MAINSTREAM))
    win.song_list._filter_bar.edit_search.setText(SONG_QUERY)
    win.dock_sequences.show()
    win.dock_sequences.raise_()
    # Im Demo-Ordner steht noch ein Typ-Filter aus dem sequence_filter-Dreh.
    # reset_filters() nimmt auch "Nur hoechstes Programm" weg: sonst zeigt
    # PL2026 nur die Sequenzen mit neuen 2026-Calls (4 Stueck). Ohne den
    # Haken: MS2026 2092, PL2026 5342 Sequenzen (Dreh 14.12.), der Wechsel
    # ist im Zaehler gut sichtbar (Schritt 7).
    win.sequences_widget.reset_filters()


def _group_button(a, label):
    """Button der Lokations-Gruppe mit dieser Beschriftung registrieren. Die
    Buttons werden bei jedem Wechsel neu gebaut, also vor jeder Benutzung."""
    for btn in a.win.player._group_buttons:
        if btn.text() == label:
            a.win.tutorial_engine.register_widget(GROUP_BTN, btn)
            return
    raise LookupError(f"Kein Gruppen-Button {label}: "
                      f"{[b.text() for b in a.win.player._group_buttons]}")


def _click_group(a, next_label):
    """Den registrierten Button klicken (der Rahmen liegt schon darauf), dann
    auf die BPM-Anzeige zeigen und den Button fuer den naechsten Schritt
    registrieren. Ein Schritt ohne point nimmt den Rahmen weg, also muss
    GROUP_BTN zu Beginn des naechsten Schritts schon stimmen."""
    from PySide6.QtCore import QTimer
    a.click(GROUP_BTN)
    QTimer.singleShot(800, lambda: a.point(BPM))
    QTimer.singleShot(1000, lambda: _group_button(a, next_label))


def _load(a):
    """Song anklicken (laedt ihn, ohne Play: keine Musik im Video). Laeuft am
    Ende von Schritt 3, damit die BPM-Anzeige in Schritt 4 schon steht."""
    a.click(SONGS, 0)


STEPS = [
    dict(say={
        "en": "Many clubs dance Mainstream and Plus at the same dance event, "
              "and specials often offer several programs at the same time. "
              "Callers Caddy now switches between them with one click.",
    },
         zoom=None),
    dict(say={
        "en": "For this, create one location per program, each with its own "
              "tempo and programs, and let them share their history. "
              "Together they form a location group.",
    }),
    dict(say={
        "en": "As soon as the current location belongs to a group, the player "
              "shows a new row: one button per location, labeled with its "
              "program.",
    },
         point=GROUP_ROW,
         zoom="player",
         do=_load,
         hold=2),
    dict(say={
        "en": "Right now we are in the mainstream part, with the mainstream "
              "tempo.",
    },
         point=BPM,
         zoom="player",
         do=lambda a: _group_button(a, PLUS_LABEL)),
    dict(say={
        "en": "Time for a Plus tip. One click on Plus switches the "
              "location, with its tempo, programs and planning.",
    },
         point=GROUP_BTN,                # PL2026, registriert in Schritt 4
         zoom="player",
         do=lambda a: _click_group(a, PLUS_LABEL),
         hold=2.5),
    dict(say={
        "en": "The BPM display follows right away.",
    },
         point=BPM),
    dict(say={
        "en": "And the sequence list now offers Plus sequences.",
    },
         point="sequences",
         zoom="sequences",
         do=lambda a: _group_button(a, MS_LABEL),
         hold=2),
    dict(say={
        "en": "Back to Mainstream: one more click.",
    },
         point=GROUP_BTN,                # MS
         zoom="player",
         do=lambda a: _click_group(a, MS_LABEL),
         hold=3),
    dict(say={
        "en": "A click on the active button opens the dance program selection, "
              "as before.",
    },
         point=GROUP_BTN),               # MS, aktiv: nur zeigen, nicht klicken
    dict(say={
        "en": "Because the locations share their history, every song you play "
              "counts for the whole dance event, no matter which part it was "
              "played in.",
    },
         point=(SONGS, 0),
         zoom="song_list"),
    dict(say={
        "en": "That's it: one dance event, several programs, one click.",
    },
         zoom=None,
         hold=2),                        # Standbild, sonst reisst das Ende ab
]
