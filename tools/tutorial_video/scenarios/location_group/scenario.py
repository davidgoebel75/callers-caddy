"""Tutorial location_group: Lokations-Gruppe im Player (intern#309, PR #238).

Ablauf: Zeile mit je einem Button pro Lokation zeigen, Song im
Mainstream-Tempo starten, per Klick auf "BASIC1" in die Class wechseln (BPM
und Sequenzliste ziehen nach), per "MS" zurueck, auf den aktiven Button
zeigen (oeffnet den Programm-Picker, wird nicht geklickt), geteilte Historie.

Braucht im Demo-Ordner (Drehbuch tutorial-videos/location_group/drehbuch.md):
- "Club X Mainstream": Programm MS, tempo_mode bpm, Ziel-BPM 128
- "Club X Class": Programm BASIC1, Ziel-BPM 122, shared_history_with =
  id von "Club X Mainstream"
- Song "Electro Blues" (YRR 049) in music/. Musik an.

Benutzt private Namen aus src/player_widget.py: PlayerWidget._group_row,
_group_buttons (nach jedem Wechsel neu gebaut, Reihenfolge nach
Lokationsname, Beschriftung = Programm-Code). Werden sie umbenannt, bricht
das Szenario (erst beim Dreh).
"""

LAYOUT = None
SKIN = "win11"

MAINSTREAM = "Club X Mainstream"
SONGS = "song_list.table"
SONG_QUERY = "YRR 049"                  # Electro Blues, mit Loop-Marken
GROUP_ROW = "player._group_row"
BPM = "player.label_bpm"
GROUP_BTN = "location_group_btn"         # zur Laufzeit registriert
CLASS_LABEL = "BASIC1"
MS_LABEL = "MS"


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
    # "Nur hoechstes Programm" an: dann wird die Liste beim Wechsel auf BASIC1
    # sichtbar kuerzer (Schritt 6b).
    seqs = win.sequences_widget
    seqs.reset_filters()
    seqs._check_only_program.setChecked(True)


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


def _load_and_play(a):
    """Song anklicken (laedt ihn), dann Play, dann Rahmen auf BPM."""
    from PySide6.QtCore import QTimer
    a.click(SONGS, 0)
    QTimer.singleShot(1500, lambda: a.point("player.btn_play"))
    QTimer.singleShot(2800, lambda: a.click("player.btn_play"))
    QTimer.singleShot(3600, lambda: a.point(BPM))
    QTimer.singleShot(3800, lambda: _group_button(a, CLASS_LABEL))


STEPS = [
    dict(say={
        "en": "Many clubs run a class during their mainstream club night, and "
              "specials often offer several dance programs at the same time. "
              "Callers Caddy now switches between them with one click.",
    },
         zoom=None),
    dict(say={
        "en": "For this, create one location per program, each with its own "
              "tempo and dance programs, and let them share their history. "
              "Together they form a location group.",
    }),
    dict(say={
        "en": "As soon as the current location belongs to a group, the player "
              "shows a new row: one button per location, labeled with its "
              "dance program.",
    },
         point=GROUP_ROW,
         zoom="player"),
    dict(say={
        "en": "Right now we are in the mainstream part. The song plays at the "
              "mainstream tempo.",
    },
         point=(SONGS, 0),
         zoom=None,
         do=_load_and_play,
         hold=5),
    dict(say={
        "en": "Time for the class tip. One click on Basic 1 switches the "
              "location, with its tempo, dance programs and planning.",
    },
         point=GROUP_BTN,                # BASIC1, registriert in _load_and_play
         zoom="player",
         do=lambda a: _click_group(a, CLASS_LABEL),
         hold=2.5),
    dict(say={
        "en": "The BPM display follows right away.",
    },
         point=BPM),
    dict(say={
        "en": "And the sequence list now only offers sequences for the class.",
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
        "en": "A click on the active button opens the dance program choice, "
              "as before.",
    },
         point=GROUP_BTN),               # MS, aktiv: nur zeigen, nicht klicken
    dict(say={
        "en": "Because the locations share their history, every song you play "
              "counts for the whole evening, no matter which part it was "
              "played in.",
    },
         point=(SONGS, 0),
         zoom="song_list"),
    dict(say={
        "en": "That's it: one club night, several programs, one click.",
    },
         zoom=None,
         do=lambda a: a.click("player.btn_fade"),
         hold=5),
]
