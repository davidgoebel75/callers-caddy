"""Tutorial sequence_filter: die Filterspalte im Sequenzen-Fenster (intern#186).

Ablauf: Filterspalte zeigen, bei Enthaelt die erste Figur eintippen, Kopf
mit Anzahl, einklappen zur Leiste, wieder aufklappen, zweite Figur, "eine
davon" gegen "alle", eine Figur per x entfernen, den Filter per "-> Filter"
als Notiz ablegen. Kopf und Leiste kommen erst nach der ersten Figur: SETUP
leert alle Filter, ohne aktiven Filter zeigen sie keine Zahl und kein
"Reset all" (Review Thomas zu #247).

Braucht: Sequenzen mit Swing Thru und mit Recycle (2_Test: etwa
3050 mit einer davon, 30 mit beiden) und eine gesetzte Lokation (sonst
fragt "-> Filter" erst danach). Keine Musik.

Benutzt private Namen aus src/sequences_widget.py: SequencesWidget
._filter_panel/_filter_rail/_label_filter_title/_btn_panel_collapse/
_btn_panel_expand/_combo_contains/_contains_rows/_radio_all/
_btn_filter_to_notes/set_filter_panel_open/reset_filters, die Zeilen der
gewaehlten Figuren (QFrame "seqContainsChip" mit QLabel und QToolButton x).
Werden sie umbenannt, bricht das Szenario (erst beim Dreh).
"""

LAYOUT = None
MUSIC = False
SKIN = "win11"
# Sonst zeigt die Liste nur Sequenzen des obersten Programms, und die
# Mainstream-Figur Swing Thru faende kaum etwas.
SETTINGS = {"sequences/only_program_default": False}

LOCATION = "Square Breakers"           # im Demo-Ordner, ohne eigenes Programm
PANEL = "sequences._filter_panel"
RAIL = "sequences._filter_rail"
TITLE = "sequences._label_filter_title"
COLLAPSE = "sequences._btn_panel_collapse"
EXPAND = "sequences._btn_panel_expand"
CONTAINS = "sequences._combo_contains"
CONTAINS_EDIT = "seq_contains_edit"     # lineEdit() der Combo, in SETUP registriert
CHIP_X = "seq_contains_x"               # x der zu entfernenden Figur, zur Laufzeit
RADIO_ALL = "sequences._radio_all"
TO_NOTES = "sequences._btn_filter_to_notes"
FIG_1 = ("swing", "Swing Thru")
FIG_2 = ("recy", "Recycle")       # Mainstream, wie Swing Thru
TYPE_STEP_MS = 120                      # wie Stage.type_text


def SETUP(a):
    win = a.win
    seqs = win.sequences_widget
    win.tutorial_engine.register_widget(CONTAINS_EDIT, seqs._combo_contains.lineEdit())
    # "-> Filter" legt eine Notiz nur mit gesetzter Lokation an. Eine Lokation
    # ohne eigenes Programm laesst die Tanzprogramm-Wahl der Sitzung stehen.
    if win.session.location is None:
        win.session.set_location(next(
            l for l in win.db.get_all_locations() if l.name == LOCATION))
    seqs.reset_filters()
    seqs.set_filter_panel_open(True)
    win.dock_sequences.show()
    win.dock_sequences.raise_()
    # "-> Filter" oeffnet die Notizen: im Video soll man sehen, wie sie aufgehen.
    if win.findChild(type(win.dock_sequences), "dock_notes") is not None:
        a.hide_dock("dock_notes")


def _add_figure(a, typed, name):
    """Teil des Namens tippen, dann im Vorschlag die Figur anklicken."""
    from PySide6.QtCore import Qt
    combo = a.win.sequences_widget._combo_contains
    # Nach dem Klick im Vorschlag bleibt der Name im Feld stehen (App-Verhalten,
    # von David am 14.12.2026 so akzeptiert): vor der naechsten Figur leeren.
    if combo.lineEdit().text():
        combo.lineEdit().clear()
    a.type_text(CONTAINS_EDIT, typed)
    popup = combo.completer().popup()

    def find_row():
        if not popup.isVisible():
            return None
        model = popup.model()
        for r in range(model.rowCount()):
            idx = model.index(r, 0)
            if str(model.data(idx, Qt.DisplayRole)).lower() == name.lower():
                popup.scrollTo(idx)
                return idx
        return None

    def pick(idx):
        def check():
            # Hat der Klick im Vorschlag die Figur nicht uebernommen: direkt waehlen.
            if name.lower() not in [n.lower() for n in a.win.sequences_widget._contains.values()]:
                hit = combo.findText(name, Qt.MatchFixedString)
                if hit <= 0:
                    raise LookupError(f"Enthaelt ohne Eintrag {name}")
                combo.setCurrentIndex(hit)
        a._glide_click(popup.viewport(), popup.visualRect(idx).center(), check)

    # Erst fertig tippen lassen, dann auf den Vorschlag warten.
    from PySide6.QtCore import QTimer
    QTimer.singleShot(400 + len(typed) * TYPE_STEP_MS + 600,
                      lambda: a._wait_for(find_row, pick, f"Vorschlag {name}"))


def _chip_x(a, name):
    """x-Knopf in der Zeile der Figur name."""
    from PySide6.QtWidgets import QLabel, QToolButton
    rows = a.win.sequences_widget._contains_rows
    for i in range(rows.count()):
        row = rows.itemAt(i).widget()
        label = row.findChild(QLabel) if row else None
        if label is not None and label.text().lower() == name.lower():
            return row.findChild(QToolButton)
    raise LookupError(f"Keine Zeile fuer {name}")


def _remove_figure(a, name):
    """Auf das x der Figur zeigen, dann klicken."""
    from PySide6.QtCore import QTimer
    a.win.tutorial_engine.register_widget(CHIP_X, _chip_x(a, name))
    a.point(CHIP_X)
    QTimer.singleShot(1400, lambda: a.click(CHIP_X))


def _filter_to_notes(a):
    """-> Filter klicken, danach auf die aufgegangenen Notizen zoomen."""
    from PySide6.QtCore import QRect, QTimer
    a.point(None)
    a.click(TO_NOTES)

    def notes():
        w = a.win.notes_widget
        return w if w is not None and w.isVisible() else None

    a._wait_for(notes, lambda w: QTimer.singleShot(400, lambda: a._zoom_global(
        QRect(w.mapToGlobal(w.rect().topLeft()), w.size()))), "Notizen")


STEPS = [
    dict(say={
        "en": "The sequence list has a new filter column. All the filters that "
              "used to be spread across the top now sit here on the left, one "
              "below the other.",
    },
         point=PANEL,
         zoom="sequences"),
    dict(say={
        "en": "New in Contains: you can add several figures. Just start typing, "
              "and the field suggests every figure that matches.",
    },
         point=CONTAINS,
         zoom=PANEL,
         do=lambda a: _add_figure(a, *FIG_1),
         hold=5),
    dict(say={
        "en": "Now a filter is active, and the heading shows how many. Reset "
              "all clears them in one go.",
    },
         point=TITLE),
    dict(say={
        "en": "Need more room for the list? Collapse the column with the arrow.",
    },
         point=COLLAPSE,
         zoom="sequences",
         do=lambda a: a.click(COLLAPSE),
         hold=1.5),
    dict(say={
        "en": "What remains is a slim bar with a funnel and the same number, so "
              "you can still see that a filter is on. One click opens the column "
              "again.",
    },
         point=RAIL,
         do=lambda a: a.click(EXPAND),
         hold=1.5),
    dict(say={
        "en": "Each figure gets its own line. Let's add a second one.",
    },
         point=CONTAINS,
         zoom=PANEL,
         do=lambda a: _add_figure(a, *FIG_2),
         hold=5),
    dict(say={
        "en": "As soon as there are two figures, you choose: any of them is "
              "enough, or all of them must be in the sequence. With all of them, "
              "only sequences with both figures stay in the list.",
    },
         point=RADIO_ALL,
         zoom="sequences",
         do=lambda a: a.click(RADIO_ALL),
         hold=3),
    dict(say={
        "en": "The cross takes a figure out again.",
    },
         zoom=PANEL,
         do=lambda a: _remove_figure(a, FIG_2[1]),
         hold=3),
    dict(say={
        "en": "With the Filter button, you keep the whole filter as a note. "
              "Click the note later, and the list is filtered exactly the same "
              "way again.",
    },
         point=TO_NOTES,
         zoom=None,
         do=lambda a: _filter_to_notes(a),
         hold=4),
    dict(say={
        "en": "And Callers Caddy remembers whether the column was open or "
              "closed for the next start.",
    },
         zoom=None),
]
