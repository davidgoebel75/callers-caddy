"""SqView-Migration: Labels, die die Erkennung bisher verpasst hat (intern#307).

Faelle aus echten Tester-Daten nachgebaut, Titel frei erfunden.
"""
import pytest

import song_match
from migration.sqview_reader import SqViewReader


def _p(name, known=()):
    p = song_match.parse_name(name, known_labels=known)
    return (p.title, p.label_name, p.number)


@pytest.mark.parametrize("name, expected", [
    # Kuerzel mit '&'
    ("Big Sky - C&W 2004", ("Big Sky", "C&W", "2004")),
    ("Old Road - R&D 1009", ("Old Road", "R&D", "1009")),
    # Klammer-Modifier direkt am Label (rechts und links)
    ("Bright Fire - ESP 227 (V)", ("Bright Fire", "ESP", "227")),
    ("GP 505 (NB) - Like The Breeze", ("Like The Breeze", "GP", "505")),
    # Label beginnt mit Ziffer (nur rechts)
    ("Long Way - 4B 6120", ("Long Way", "4B", "6120")),
    ("Far East - 1 World 005", ("Far East", "1 World", "005")),
    # Suffix-Buchstabe mit Leerzeichen
    ("UR 101 A - Sea Shore", ("Sea Shore", "UR", "101A")),
    # Apostroph im Mehrwort-Label
    ("Rose Rag - Ramblin' Rose 1001", ("Rose Rag", "Ramblin' Rose", "1001")),
    # Markierungs-Kuerzel mit Komma vor dem Label
    ("N , RYL 0120 - Blue Eyes", ("Blue Eyes", "RYL", "0120")),
    ("N, SIR 303 - Happy Hobo", ("Happy Hobo", "SIR", "303")),
    # Label vorne und hinten (Download-Namen)
    ("GP 508 (NL) - Sea Dance - GP 508 (NL)", ("Sea Dance", "GP", "508")),
    ("ESP 227 - Bright Fire - ESP 227", ("Bright Fire", "ESP", "227")),
])
def test_bisher_verpasste_labels(name, expected):
    assert _p(name) == expected


def test_komma_im_titel_bleibt_stehen():
    # Kein Label direkt nach dem Komma -> Praefix ist Teil des Titels
    assert _p("Oh, Sunny Day - RR 101") == ("Oh, Sunny Day", "RR", "101")
    assert _p("Oh, Sunny Day")[1:] == ("", "")


def test_mehrwort_mit_kurzer_nummer_nur_bei_bekanntem_label():
    known = {"Chicago Country", "Square Tunes"}
    assert _p("Green Field - Chicago Country 23", known) == (
        "Green Field", "Chicago Country", "23")
    assert _p("Blue Hill - Square Tunes 1", known) == (
        "Blue Hill", "Square Tunes", "1")
    # Ohne Katalogwissen kein Label - und keine Fehlerkennung bei Titeln
    assert _p("Green Field - Chicago Country 23")[1:] == ("", "")
    assert _p("Holiday - Holiday Medley II", known)[1:] == ("", "")


def test_bekanntes_kuerzel_mit_ziffer_vorn_auch_links():
    assert _p("7C 23 - Sunny Hill", {"7C"}) == ("Sunny Hill", "7C", "23")


def test_bekanntes_label_nur_mit_kurzem_suffix():
    known = {"GWR", "CHIC", "RIV"}
    # Freitext hinter der Nummer ist kein Label-Suffix
    assert _p("GWR 143 FOR BOY - The One", known)[1:] == ("", "")
    assert _p("CHIC 1040 Oh Happy Day - NM", known)[1:] == ("", "")
    assert _p("RIV 560 v2 - Good Night", known)[1:] == ("", "")
    assert _p("RIV 560a - Good Night", known) == ("Good Night", "RIV", "560a")


@pytest.mark.parametrize("name", [
    "Small Town - Royal GE III",
    "Help Me - County Line 4",
    "GWR 143 FOR BOY - The One",
    "Holiday - Holiday Medley II",
])
def test_label_vermutet(name):
    assert song_match.label_suspected(name)


@pytest.mark.parametrize("name", [
    "Some Band - Some Tune",
    "RPO - Hooked on Bach",        # Kuenstler-Kuerzel, kein Label
    "Singer Name - Mit 66 Jahren",
    "1 Party Band - Summer Song",  # fuehrende Tracknummer
    "X-Files",
    "Pullman Song 1",              # ohne Trenner
])
def test_label_nicht_vermutet(name):
    assert not song_match.label_suspected(name)


def test_song_dict_setzt_label_check():
    d = SqViewReader._make_song_dict(None, "Small Town - Royal GE III.mp3",
                                     "C:\\SqView\\MP3\\Small Town - Royal GE III.mp3")
    assert d["label_check"] is True and d["label"] == ""
    d = SqViewReader._make_song_dict(None, "Big Sky - C&W 2004.mp3",
                                     "C:\\SqView\\MP3\\Big Sky - C&W 2004.mp3")
    assert d["label_check"] is False and d["label"] == "C&W 2004"


# --- Kennziffer / Tracknummer vor dem Titel (intern#307) ---

from migration.sqview_reader import split_title_prefix  # noqa: E402


@pytest.mark.parametrize("title, expected", [
    ("1 Glory Road", ("Glory Road", "1")),
    ("0 Some Band - Some Tune", ("Some Band - Some Tune", "0")),
    ("2 Arms of Sun", ("Arms of Sun", "2")),
    ("0 8 Days A Week", ("8 Days A Week", "0")),    # nur EINE Ebene
    ("02 Big Paradise", ("Big Paradise", "")),      # CD-Tracknummer
    ("00Rock Night", ("Rock Night", "")),           # ... ohne Leerzeichen
    ("007 Agent", ("007 Agent", "")),
    ("0815 Tune", ("0815 Tune", "")),
    ("8 Days A Week", ("8 Days A Week", "")),       # echte Titel bleiben
    ("9 to 5", ("9 to 5", "")),
    ("10 Meter geh", ("10 Meter geh", "")),
    ("50 Ways To Go", ("50 Ways To Go", "")),
    ("1-800", ("1-800", "")),
    ("Sunny Hill", ("Sunny Hill", "")),
])
def test_split_title_prefix(title, expected):
    assert split_title_prefix(title) == expected


def test_song_dict_kennziffer():
    d = SqViewReader._make_song_dict(None, "RYL 610 - 1 Glory Road.mp3",
                                     "C:\\SqView\\MP3\\RYL 610 - 1 Glory Road.mp3")
    assert (d["title"], d["label"], d["title_mark"]) == (
        "Glory Road", "RYL 610", "1")


def test_label_vorne_und_hinten_ist_variante():
    """Die NL-Datei mit doppeltem Label gehoert zum Song ohne Zusatz."""
    import zip_import
    from migration import sqview_variants as v
    m, l, r = v._lists()
    assert (zip_import.song_key("GP 508 (NL) - Sea Dance - GP 508 (NL)", m, l, r)
            == zip_import.song_key("GP 508 - Sea Dance", m, l, r))
