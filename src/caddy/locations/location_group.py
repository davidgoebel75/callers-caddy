"""Lokations-Gruppe: Beschriftung der Lokations-Buttons im Player (intern#309).

Eine Lokations-Gruppe (Location Group, siehe GLOSSARY.md) sind Lokationen, die
ihre Historie mit derselben Lokation teilen (`locations.shared_history_with`,
BL-178 P2; die Gruppe liefert SongDatabase.get_history_group). Typisch: ein
Club mit "Club X Mainstream" und "Club X Class", jede mit eigenem Tempo und
eigenen Tanzprogrammen.

Gehoert die aktuelle Lokation zu einer Gruppe mit mindestens zwei Lokationen,
zeigt der Player unter dem Info-Streifen eine eigene Zeile mit einem Button je
Lokation. Der Tanzprogramm-Button im Info-Streifen bleibt davon unberuehrt.
Hier steht nur die Regel, was auf den Buttons steht; Qt und DB bleiben draussen.
"""
from dataclasses import dataclass

from program_selection import top_program

QT_FREE = True


@dataclass(frozen=True)
class LocationGroupSegment:
    location_id: int
    location_name: str
    label: str          # Text auf dem Button
    codes: tuple        # alle Programm-Codes dieser Lokation (fuer den Tooltip)
    is_active: bool     # die aktuelle Lokation der Sitzung


def location_group_segments(group_rows, programs, program_ids_by_location,
                            active_id, session_program_ids=None):
    """Ein Button je Lokation der Lokations-Gruppe der aktiven Lokation.

    group_rows: [(location_id, name), ...] aus get_history_group, nach Name sortiert.
    programs: Liste aus get_all_dance_programs().
    program_ids_by_location: {location_id: [program_id, ...]} (inkl. Legacy-Fallback).
    active_id: aktuelle Lokation der Sitzung.
    session_program_ids: Tanzprogramm-Wahl, die fuer die aktive Lokation gilt.
        Der aktive Button zeigt sie, damit eine Aenderung im Programm-Picker
        sichtbar wird.

    Rueckgabe: Liste von LocationGroupSegment, leer bei weniger als zwei
    Lokationen (dann bleibt die Zeile im Player ausgeblendet).

    Beschriftung = Code des obersten Programms. Haben zwei Buttons denselben
    Code oder hat eine Lokation kein Programm, steht dort der Lokationsname.

    Ausnahme aktive Lokation: Sie zeigt immer die Tanzprogramm-Wahl der
    Sitzung, auch wenn sie selbst kein Programm hat. Eine Lokation ohne
    Programm laesst die Wahl der Sitzung beim Wechsel stehen, also gilt fuer
    sie, was die Sitzung gerade tanzt. Der Button zeigt, was gilt, und kann
    dann denselben Code tragen wie eine andere Lokation der Gruppe (die zeigt
    dann ihren Namen). Gewollt so (David, Review PR 238).
    """
    rows = list(group_rows or [])
    if len(rows) < 2 or active_id not in {r[0] for r in rows}:
        return []
    code_by_id = {p[0]: p[1] for p in programs or []}

    labels, codes_of = {}, {}
    for loc_id, _name in rows:
        pids = program_ids_by_location.get(loc_id) or []
        if loc_id == active_id and session_program_ids is not None:
            pids = session_program_ids
        _top_id, top_code = top_program(programs, pids)
        labels[loc_id] = top_code
        codes_of[loc_id] = tuple(c for c in (code_by_id.get(p) for p in pids) if c)

    seen = {}
    for label in labels.values():
        if label:
            seen[label] = seen.get(label, 0) + 1

    out = []
    for loc_id, name in rows:
        label = labels[loc_id]
        if not label or seen.get(label, 0) > 1:
            label = name
        out.append(LocationGroupSegment(loc_id, name, label, codes_of[loc_id],
                                        loc_id == active_id))
    return out
