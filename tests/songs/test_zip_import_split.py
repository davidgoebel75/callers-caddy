"""ZIP-Import: mehrere Songs in einem ZIP (intern#125).

Nachgebaut aus dem Nutzer-Fall: Eine Patter-Lieferung mit zwei Titeln, je mit
Extended-Version, landete als EIN Song. Die Tests pruefen den Splitter
(Aufteilen nur mit eigener Hauptspur je Song), die Typ-Vorbelegung nach Lyrics
und im Preview das Umschalten je ZIP sowie den Duplikat-Hinweis.
"""
import zipfile

import pytest

import zip_import

RED_FEATHER = ["let's dance.mp3", "let's dance-extended.mp3",
               "red feather.mp3", "red feather-extended.mp3"]


@pytest.fixture
def make_zip(tmp_path):
    def _make(name, files):
        p = tmp_path / name
        with zipfile.ZipFile(p, "w") as zf:
            for f in files:
                zf.writestr(f, b"x")
        return str(p)
    return _make


@pytest.fixture
def analyze(tmp_path):
    results = []

    def _run(*zips):
        r = zip_import.analyze(list(zips), dest_dir=str(tmp_path / "out"))
        results.append(r)
        return r
    yield _run
    for r in results:
        zip_import.cleanup(r)


def _titles(bundles):
    return [b.title for b in bundles]


def test_zwei_patter_mit_extended_werden_erkannt(make_zip, analyze):
    r = analyze(make_zip("2002 Red Feather.zip", RED_FEATHER))
    g = r.zips[0]
    assert g.is_multi
    assert _titles(g.split) == ["Let's Dance", "Red Feather"]
    for b in g.split:
        assert [a.label_text for a in b.audio] == ["Instrumental", "Extended"]
        assert not b.singing_suggested       # keine Lyrics -> Patter
    # Ohne Entscheidung bleibt es beim bisherigen Verhalten: ein Song.
    assert len(r.bundles) == 1


def test_umschalten_auf_getrennt(make_zip, analyze):
    r = analyze(make_zip("2002 Red Feather.zip", RED_FEATHER))
    r.zips[0].use_split = True
    r.refresh_bundles()
    assert _titles(r.bundles) == ["Let's Dance", "Red Feather"]
    assert r.is_complete


def test_bundle_mit_vielen_songs_und_lyrics(make_zip, analyze):
    r = analyze(make_zip("Sale.zip", [
        "Song Alpha.mp3", "Song Alpha (V).mp3", "Beta Blues.mp3",
        "Gamma Ray.mp3", "Beta Blues.rtf", "cue.pdf"]))
    g = r.zips[0]
    assert _titles(g.split) == ["Beta Blues", "Gamma Ray", "Song Alpha"]
    beta, gamma, alpha = g.split
    assert [lc.filename for lc in beta.lyrics] == ["Beta Blues.rtf"]
    assert beta.singing_suggested and not gamma.singing_suggested
    assert [a.label_text for a in alpha.audio] == ["Instrumental", "Vocal"]
    # Unzuordenbare Lyrics fallen nur in der geteilten Sicht unter "Sonstige".
    assert g.unassigned == ["cue.pdf"]
    assert r.other_files == []
    g.use_split = True
    r.refresh_bundles()
    assert r.other_files == [("cue.pdf", zip_import.UNASSIGNED_LYRICS_REASON)]
    assert r.is_complete


@pytest.mark.parametrize("files", [
    ["RR 123 - Some Song.mp3", "RR 123 - Some Song (V).mp3", "RR123.rtf"],
    ["Alpha.mp3", "Beta (V).mp3"],          # zweiter "Song" ohne Hauptspur
    ["Title.mp3", "Title-extended.mp3"],
])
def test_kein_split_ohne_eigene_hauptspur_je_song(make_zip, analyze, files):
    r = analyze(make_zip("pkg.zip", files))
    assert not r.zips[0].is_multi
    assert len(r.bundles) == 1


def test_singing_nur_mit_lyrics(make_zip, analyze):
    r = analyze(make_zip("RR 123.zip", [
        "RR 123 - Some Song.mp3", "RR 123 - Some Song (V).mp3", "RR123.rtf"]))
    assert r.bundles[0].singing_suggested   # ein Song: jede Lyrics-Datei zaehlt
    r = analyze(make_zip("Patter.zip", ["Hoedown.mp3"]))
    assert not r.bundles[0].singing_suggested


def test_song_key_zieht_modifier_und_rollen_ab():
    lists = zip_import.ImportLists.defaults()
    args = (lists.modifiers.effective(), lists.labels.effective(),
            lists.roles.effective())
    assert zip_import.song_key("red feather-extended", *args) == "redfeather"
    assert zip_import.song_key("Red Feather (V)", *args) == "redfeather"


@pytest.mark.parametrize("stem,label", [
    ("XY 412 - One Call Away BGV", "Background Vocals"),
    ("XY 412 - One Call Away No Melody", "No Melody"),
    ("XY 412 - One Call Away BGV No Melody", "Background Vocals, No Melody"),
])
def test_freie_zusatzwoerter_am_ende_mehrwortig(stem, label):
    """intern#307: 'No Melody' (zwei Woerter) und zwei Zusaetze hintereinander."""
    lists = zip_import.ImportLists.defaults()
    args = (lists.modifiers.effective(), lists.labels.effective(),
            lists.roles.effective())
    assert zip_import.song_key(stem, *args) == "onecallaway"
    cls = zip_import.classify_audio(stem, *args)
    assert cls['label_text'] == label and not cls['is_main']
    # Ein Titel, der nur aus Zusatzwoertern besteht, bleibt stehen.
    assert zip_import.song_key("No Melody", *args) == "nomelody"


# ---------------------------------------------------------------------------
# Preview-Dialog
# ---------------------------------------------------------------------------

def _dialog(result, dup_lookup=None, tmp_path=None):
    from zip_import_dialog import ZipImportPreviewDialog
    lists = zip_import.ImportLists.defaults()
    return ZipImportPreviewDialog(result, lists, str(tmp_path / "lists.json"),
                                  dup_lookup=dup_lookup)


def test_preview_umschalten_je_zip(qapp, make_zip, analyze, tmp_path):
    r = analyze(make_zip("2002 Red Feather.zip", RED_FEATHER),
                make_zip("Patter.zip", ["Hoedown.mp3"]))
    r.zips[0].use_split = True
    r.refresh_bundles()
    dlg = _dialog(r, tmp_path=tmp_path)
    # Reihenfolge je ZIP; ohne Label im MP3-Namen kommt der Titel wie bisher
    # aus dem ZIP-Namen ("Patter").
    assert [d["title"] for d in dlg.get_decisions()] == \
        ["Let's Dance", "Red Feather", "Patter"]
    # Typ-Vorbelegung: alle ohne Lyrics -> Patter
    assert all(d["is_pattern"] and not d["is_singing"] for d in dlg.get_decisions())

    dlg._on_split_toggled(r.zips[0], merged=True)
    decisions = dlg.get_decisions()
    assert len(decisions) == 2
    assert len(decisions[0]["audio"]) == 4
    dlg._on_split_toggled(r.zips[0], merged=False)
    assert len(dlg.get_decisions()) == 3


def test_preview_duplikat_bietet_anhaengen_an(qapp, make_zip, analyze, tmp_path):
    r = analyze(make_zip("2002 Red Feather.zip", RED_FEATHER))
    r.zips[0].use_split = True
    r.refresh_bundles()
    existing = {"let's dance.mp3": "Let's Dance"}
    dlg = _dialog(r, dup_lookup=existing.get, tmp_path=tmp_path)
    by_title = {d["title"]: d for d in dlg.get_decisions()}
    assert by_title["Let's Dance"]["attach_new"] is True
    assert by_title["Red Feather"]["attach_new"] is False
    # Haken abwaehlen -> nichts anhaengen
    ui = next(u for u in dlg._bundles_ui if u["title"].text() == "Let's Dance")
    ui["dup_chk"].setChecked(False)
    by_title = {d["title"]: d for d in dlg.get_decisions()}
    assert by_title["Let's Dance"]["attach_new"] is False


# --- Grenzfaelle der Label-/Modifier-Erkennung (Selbst-Review PR #249) ------

def test_zweiter_modifier_nur_mit_mehr_als_einem_zeichen():
    mm = zip_import.DEFAULT_MODIFIERS
    assert zip_import.strip_trailing_word_modifier("Special K V", mm) == ("Special K", "V")
    assert zip_import.split_trailing_modifiers(
        "One Call Away BGV No Melody", mm) == ("One Call Away", ["BGV", "No Melody"])


def test_kuenstler_mit_ziffer_und_jahr_ist_kein_label():
    assert zip_import.split_title_label("Shout - 50 Cent 2003") == ("Shout - 50 Cent 2003", "")
    assert zip_import.split_title_label("Hello - 4B 6120") == ("Hello", "4B 6120")


def test_bekanntes_label_mit_klammer_modifier():
    lm = {"Chicago Country": ""}
    assert zip_import.split_title_label(
        "Some Song - Chicago Country 123 (V)", lm) == ("Some Song", "Chicago Country 123 (V)")


# --- Zusatz im Songtitel (intern#326) ---------------------------------------

ARROW = ["ARROW 1158 - Don't Bring Me Down LEADS.mp3",
         "ARROW 1158 - Don't Bring Me Down NO LEADS.mp3",
         "ARROW 1158 - Don't Bring Me Down VOCALS by Mike Seastrom.mp3",
         "ARROW 1158 - Dont Bring Me Down BGV.mp3"]


@pytest.mark.parametrize("files", [ARROW, ARROW[::-1], ARROW[2:] + ARROW[:2]])
def test_leads_steht_nicht_im_titel(make_zip, analyze, files):
    b, = analyze(make_zip("ARROW 1158.zip", files)).bundles
    assert (b.title, b.label) == ("Don't Bring Me Down", "ARROW 1158")
    labels = {a.filename: a.label_text for a in b.audio}
    assert labels[ARROW[0]] == "With Lead"
    assert labels[ARROW[1]] == "No Lead Instrument"
    # Hauptspur bleibt eine Instrumentalfassung, egal wie das ZIP sortiert ist
    assert b.audio[0].filename in ARROW[:2]


def test_titel_bleibt_beim_umsortieren(qapp, make_zip, analyze, tmp_path):
    dlg = _dialog(analyze(make_zip("ARROW 1158.zip", ARROW)), tmp_path=tmp_path)
    table = dlg._bundles_ui[0]["mp3"]
    # Wie nach dem Drop (den echten prueft test_zip_import_reorder.py)
    row = next(r for r in range(table.rowCount())
               if table.item(r, 0).text() == ARROW[1])
    for col in range(table.columnCount()):
        below, top = table.takeItem(row, col), table.takeItem(0, col)
        table.setItem(0, col, below)
        table.setItem(row, col, top)
    table.on_reorder()
    decision, = dlg.get_decisions()
    assert decision["audio"][0]["path"].endswith("Down NO LEADS.mp3")
    assert decision["title"] == "Don't Bring Me Down"


@pytest.mark.parametrize("names,title", [
    (["Vitamin C"], "Vitamin C"),
    (["Vitamin C", "Vitamin C V"], "Vitamin C"),
    (["Vitamin C", "Vitamin C (V)"], "Vitamin C"),
    (["Vitamin C NL", "Vitamin C V"], "Vitamin C"),
    (["Last Call"], "Last Call"),
    (["Last Call V", "Last Call NL"], "Last Call"),
    (["Some Song L", "Some Song NL"], "Some Song"),
    (["Some Song Remake", "Some Song V", "Some Song NL"], "Some Song Remake"),
    (["Some Song BGV", "Some Song BGV No Melody", "Some Song V"], "Some Song"),
])
def test_zusatz_faellt_nur_mit_zweiter_fassung_weg(make_zip, analyze, names, title):
    b, = analyze(make_zip("pkg.zip", [f"XY 412 - {n}.mp3" for n in names])).bundles
    assert b.title == title


def test_zwei_songs_mit_leads_werden_geteilt(make_zip, analyze):
    g = analyze(make_zip("pkg.zip", [
        f"XY {n} {m}.mp3" for n in ("412 - Some Song", "413 - Blue Moon")
        for m in ("LEADS", "NO LEADS")])).zips[0]
    assert _titles(g.split) == ["Blue Moon", "Some Song"]


@pytest.mark.parametrize("first,second", [
    ("Leads", "No Leads"), ("V", "NL"), ("BGV No Melody", "V")])
def test_bindestrich_vor_dem_zusatz_faellt_mit_weg(make_zip, analyze, first, second):
    b, = analyze(make_zip("pkg.zip", [
        f"XY 412 - Some Song - {m}.mp3" for m in (first, second)])).bundles
    assert (b.title, b.label) == ("Some Song", "XY 412")


@pytest.mark.parametrize("mods,main", [
    (["BGV", "LEADS", "NO LEADS", "VOCALS by X"], "LEADS"),
    (["VOCALS by X", "NO LEADS", "LEADS", "BGV"], "NO LEADS"),
    (["VOCALS by X", "LEADS"], "LEADS"),
])
def test_hauptspur_wenn_der_titel_auf_ein_zusatzwort_endet(
        make_zip, analyze, mods, main):
    b, = analyze(make_zip("pkg.zip", [
        f"XY 412 - Last Call {m}.mp3" for m in mods])).bundles
    assert b.audio[0].filename == f"XY 412 - Last Call {main}.mp3"


def test_reine_instrumentalfassung_vor_der_mit_gesang(make_zip, analyze):
    b, = analyze(make_zip("pkg.zip", [
        f"XY 412 - Some Song {m}.mp3" for m in ("BGV NO LEADS", "NO LEADS")])).bundles
    assert b.audio[0].filename == "XY 412 - Some Song NO LEADS.mp3"


def test_teilen_wenn_ein_titel_auf_ein_zusatzwort_endet(make_zip, analyze):
    g = analyze(make_zip("pkg.zip", [
        f"XY {n} {m}.mp3" for n in ("412 - Last Call", "413 - Blue Moon")
        for m in ("LEADS", "NO LEADS")])).zips[0]
    assert sorted(_titles(g.split)) == ["Blue Moon", "Last Call"]
