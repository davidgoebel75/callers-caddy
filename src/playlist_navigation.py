"""Playlist-Navigation fuer die Rule-Action "Go To Playlist Song" (intern#320).

Qt-frei: berechnet nur, welcher Playlist-Eintrag das Ziel ist und ob der
aktuelle Song als gespielt markiert werden soll. Laden/Stoppen macht der
Aufrufer (main.py).

Regeln (Entscheidungen David, 20.12.2026):
- Gespielt-Markierungen werden nie zurueckgenommen, auch nicht bei Previous.
- "Mark current as played" (mark_played): Auto = an bei Next/Next unplayed,
  sonst aus.
"""
from __future__ import annotations

NEXT_UNPLAYED = "Next unplayed"
NEXT = "Next"
PREVIOUS = "Previous"
FIRST = "First"
FIRST_UNPLAYED = "First unplayed"
LAST = "Last"

TARGETS = [NEXT_UNPLAYED, NEXT, PREVIOUS, FIRST, FIRST_UNPLAYED, LAST]

MARK_AUTO = "Auto"
MARK_YES = "Yes"
MARK_NO = "No"

MARK_CHOICES = [MARK_AUTO, MARK_YES, MARK_NO]

_MARK_BY_DEFAULT = {NEXT_UNPLAYED, NEXT}


def should_mark_played(target: str, mark_played: str = MARK_AUTO) -> bool:
    """Soll der aktuelle Song vor dem Wechsel als gespielt markiert werden?"""
    if mark_played == MARK_YES:
        return True
    if mark_played == MARK_NO:
        return False
    return target in _MARK_BY_DEFAULT


def resolve_target(played: list[bool], current: int, target: str,
                   mark_current: bool = False) -> int:
    """Index des Zielsongs oder -1, wenn es keinen gibt.

    played:       Gespielt-Flag je Playlist-Eintrag (in Playlist-Reihenfolge)
    current:      aktueller Index (-1 = aktueller Song nicht in der Playlist)
    mark_current: wird der aktuelle Song vor dem Wechsel als gespielt
                  markiert? (wirkt auf "First unplayed")

    Ziel = aktueller Eintrag (z. B. First, wenn man schon vorn steht) zaehlt
    als "kein Wechsel" und liefert -1.
    """
    n = len(played)
    if n == 0:
        return -1

    def unplayed(i: int) -> bool:
        if mark_current and i == current:
            return False
        return not played[i]

    # Relative Ziele brauchen einen aktuellen Eintrag; ohne ihn (Song nicht
    # in der Playlist) passiert nichts. First/Last/First unplayed gehen immer.
    if target in (NEXT_UNPLAYED, NEXT, PREVIOUS) and current < 0:
        return -1

    if target == NEXT_UNPLAYED:
        idx = next((i for i in range(current + 1, n) if unplayed(i)), -1)
    elif target == NEXT:
        idx = current + 1 if current + 1 < n else -1
    elif target == PREVIOUS:
        idx = current - 1 if current > 0 else -1
    elif target == FIRST:
        idx = 0
    elif target == FIRST_UNPLAYED:
        idx = next((i for i in range(n) if unplayed(i)), -1)
    elif target == LAST:
        idx = n - 1
    else:
        return -1

    if idx == current:
        return -1
    return idx
