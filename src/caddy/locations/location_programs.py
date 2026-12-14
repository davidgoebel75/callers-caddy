"""Tanzprogramme, die ein Lokationswechsel in die aktuelle Sitzung bringt.

Hat die Lokation Programme, uebernimmt die Sitzung sie. Hat sie keine, bleibt
die bisherige Wahl der Sitzung stehen (das Tanzprogramm ist session-global).
main ruft das bei jedem Lokationswechsel; die Tests haengen dieselbe Funktion
an die Sitzung, statt sie nachzubauen (intern#309).
"""

QT_FREE = True


def apply_location_programs(session, db, location):
    """Setzt die Programme der Lokation in die Sitzung, wenn sie welche hat.

    Rueckgabe: die Programm-IDs der Lokation (leer, wenn sie keine hat).
    """
    ids = db.get_effective_location_program_ids(location)
    if ids:
        session.set_program_ids(ids)
    return ids
