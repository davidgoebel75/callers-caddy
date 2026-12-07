"""Sequenz-Filter: Ableitung der Abfrage-Parameter (intern#113).

Qt-frei. SequencesWidget haelt seine Filter als SequenceFilter und ruft
query_args() auf, tools/seq_invariants.py nutzt dieselbe Regel ueber
filter_query_args(). Das Ergebnis geht per **args an
SongDatabase.get_filtered_count / get_filtered_sequences /
get_filtered_sequence_ids / get_filtered_value_combos.
"""
from dataclasses import dataclass, replace

QT_FREE = True


@dataclass(frozen=True)
class SequenceFilter:
    """intern#186: Der ganze Filterzustand der Sequenzliste als ein Wert.

    Mengen sind ODER-verknuepft, Enthaelt wahlweise UND (contains_all). Leere
    Menge = kein Filter. Tanzprogramm-Wahl und ausgeblendete Sequenzen gehoeren
    nicht dazu: Sie kommen aus Sitzung und Rechtsklick und gehen erst in
    query_args() ein. Ein Wert, damit er sich spaeter als Ganzes speichern
    laesst (Abendplanung, intern#186)."""
    contains: tuple = ()           # entity_ids in Wahl-Reihenfolge
    contains_all: bool = False     # UND statt ODER
    limit: float | None = None     # Teaching-Order des Limits
    only: bool = False             # Nur-Filter
    types: frozenset = frozenset()
    difficulties: frozenset = frozenset()
    tags: frozenset = frozenset()
    text: str = ""               # Freitext: Teilwort in den Call-Texten

    def without_values(self):
        """Derselbe Filter ohne Typ, Schwierigkeit und Tags (fuer
        SongDatabase.get_filtered_value_combos)."""
        return replace(self, types=frozenset(), difficulties=frozenset(),
                       tags=frozenset())

    def query_args(self, *, bands=None, show_hidden=False,
                   include_hidden=False) -> dict:
        return filter_query_args(
            contains=self.contains, contains_all=self.contains_all,
            limit=self.limit, only=self.only, seq_type=self.types,
            difficulty=self.difficulties, tags=self.tags, text=self.text, bands=bands,
            show_hidden=show_hidden, include_hidden=include_hidden)


def _values(v):
    """Text, Menge oder None -> sortiertes Tupel oder None (kein Filter)."""
    if not v:
        return None
    return (v,) if isinstance(v, str) else tuple(sorted(v))


def filter_query_args(*, contains=None, contains_all=False, limit=None,
                      only=False, seq_type=None, difficulty=None, tags=None,
                      text=None, bands=None, show_hidden=False, include_hidden=False) -> dict:
    """Zentrale Ableitung ALLER Filter-Parameter fuer die Sequenz-Abfragen.

    contains   = entity_id(s) des Enthaelt-Filters (Text, Menge oder None);
                 contains_all = alle muessen vorkommen (UND), sonst eine (ODER)
    seq_type, difficulty, tags = Text, Menge (ODER) oder None
    text       = Freitext: Teilwort in irgendeinem Call-Text (leer = kein Filter)
    limit      = Teaching-Order des Limits (oder None)
    only       = Nur-Filter angehakt
    bands      = Band-Menge der Tanzprogramm-Wahl (oder None/leer)
    show_hidden = "Auch ausgeblendete Sequenzen anzeigen" (intern#119) aktiv
    include_hidden = Stufe "immer anzeigen" (intern#258): rote Sequenzen kommen
                 dazu, die Tanzprogramm-Wahl filtert die uebrigen weiter. Limit
                 und "Nur" lassen rote durch, Enthaelt/Typ/Tags/Freitext nicht.
                 show_hidden geht vor (setzt die Wahl ganz aus).

    intern#156: Sequenzen ohne Einstufung (mind. ein Call-Text ohne tanzbare
    Zuordnung) haben unbekannten Inhalt und sind standardmaessig aus — auch ohne
    Tanzprogramm-Wahl. show_hidden zeigt sie und setzt dazu die
    Tanzprogramm-Wahl aus; include_hidden zeigt sie, ohne die Wahl auszusetzen.

    Mit Tanzprogramm-Wahl wirkt das Limit als FEINE Teaching-Order-Obergrenze
    (cover_max_to) INNERHALB der Baender — nicht als Band-Reduktion. So schliesst
    "Limit = Spin Chain Thru" die spaeter gelehrten Figuren desselben Bandes
    (Recycle) korrekt aus. Der Nur-Filter setzt dort die Baender UNTER dem
    obersten: angezeigt werden nur Sequenzen, die das oberste Band wirklich
    brauchen. Bei nur einem Band gibt es nichts darunter (None).

    Ohne Tanzprogramm-Wahl gilt der Alt-Pfad: Limit als max_to, Nur-Filter als
    Untergrenze min_to = Programm-Start des Limits (Ganzzahlteil der
    Teaching-Order, z.B. 50.0 bei einem A1-Limit). Ohne Limit kein Nur-Filter.
    """
    args = dict(
        entity_id_filter=_values(contains),
        contains_all=bool(contains_all),
        type_filter=_values(seq_type),
        difficulty_filter=_values(difficulty),
        tags_filter=_values(tags),
        text_filter=(text or "").strip() or None,
        hide_unmapped=not (show_hidden or include_hidden),
        unmapped_pass=include_hidden and not show_hidden,
    )
    if show_hidden:
        bands = None
    if bands:
        below = set(bands) - {max(bands)} if only else None
        args.update(
            max_to_filter=None,
            min_to_filter=None,
            bands_filter=bands,
            bands_below_filter=below or None,
            cover_max_to=limit,
        )
    else:
        args.update(
            max_to_filter=limit,
            min_to_filter=float(int(limit)) if only and limit is not None else None,
            bands_filter=None,
            bands_below_filter=None,
            cover_max_to=None,
        )
    return args


def value_counts(combos, flt: SequenceFilter):
    """intern#186: Gesamtzahl und Anzahl je Wert der Filterspalte aus einer
    gruppierten Abfrage ([(type, difficulty, tags, anzahl), ...], ohne Typ-,
    Schwierigkeits- und Tag-Filter gezaehlt).

    Rueckgabe (gesamt, {typ: n}, {schwierigkeit: n}, {tag: n}). Jede Liste zaehlt
    unter den UEBRIGEN Filtern (die eigene Wahl zaehlt nicht mit), die
    Gesamtzahl unter allen. Leere Werte zaehlen nur zur Gesamtzahl."""
    wanted = (flt.types, flt.difficulties, flt.tags)
    total = 0
    counts = ({}, {}, {})
    for *values, n in combos:
        hits = [not sel or v in sel for v, sel in zip(values, wanted)]
        if all(hits):
            total += n
        for i, v in enumerate(values):
            if v and all(h for j, h in enumerate(hits) if j != i):
                counts[i][v] = counts[i].get(v, 0) + n
    return (total, *counts)
