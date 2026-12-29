"""Geteilte Historie: Verweisketten zwischen Lokationen aufloesen (intern#311).

Teilt eine Lokation ihre Historie, zeigt `locations.shared_history_with` auf die
Lokation, unter der alle Plays der Gruppe stehen. Dieser Verweis muss immer
DIREKT auf diese fuehrende Lokation zeigen, denn die Abfragen in song_db folgen
nur einem Schritt. Versionen bis 2.2.2 konnten Ketten (A -> B -> C) und daraus
auch Ringe (B -> C -> B) hinterlassen.
"""

QT_FREE = True


def _leader(links, start):
    """Fuehrende Lokation von start; im Ring die mit der kleinsten ID."""
    path = [start]
    while (target := links.get(path[-1])) is not None:
        if target in path:
            return min(path[path.index(target):])
        path.append(target)
    return path[-1]


def chained_links(links):
    """Gibt {location_id: neuer Verweis} fuer alle Verweise zurueck, die nicht
    direkt auf die fuehrende Lokation zeigen. None heisst: fuehrt selbst.

    links: {location_id: shared_history_with}, nur gesetzte Verweise.
    """
    changes = {}
    for location_id, target in links.items():
        leader = _leader(links, location_id)
        new_target = None if leader == location_id else leader
        if new_target != target:
            changes[location_id] = new_target
    return changes
