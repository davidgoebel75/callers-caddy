"""Aufbereitung des Square-Flow-Ergebnisses fuer die Anzeige (intern#247)."""
from caddy.choreo import flow_info


def test_hinweise_bei_abbruch_und_ergaenzung():
    r = {"stufe1": False, "fail_card": 1, "urteil": None, "type": "",
         "read_as": [{"card": 0, "text": "Heads Bend The Line", "kind": "kontext",
                      "meaning": True},
                     {"card": 2, "text": "Allemande Left", "kind": "roh", "meaning": False}]}
    lines, strong = flow_info.hint_lines(r, ("Bend The Line", "Boys Rnu", "L.A."))
    assert strong
    assert "Boys Rnu" in lines[0]
    assert any("Heads Bend The Line" in x for x in lines)
    assert not any("Allemande Left" in x for x in lines)


def test_detail_info_engine_fehlt_oder_stuerzt_ab():
    missing = flow_info.detail_info(("Dosado",), {"error": "engine_missing"})
    assert missing["warn"] and missing["warn_text"]
    crash = flow_info.detail_info(("Dosado",), {"error": "BrokenPipeError: x"})
    assert crash["warn"] and "BrokenPipeError" in crash["warn_text"]
    assert "beats" not in crash
    assert flow_info.detail_info(("Dosado",), None) is None


def test_detail_info_mit_ergebnis():
    r = {"stufe1": True, "urteil": "gruen", "type": "Singer", "card_beats": [8, 16],
         "beats_total": 24, "fail_card": None, "read_as": []}
    info = flow_info.detail_info(("Dosado", "Swing"), r)
    assert info == {"beats": [8, 16], "total": 24, "singer": True, "fail_card": None,
                    "warn": False, "warn_text": ""}
    rot = flow_info.detail_info(("Dosado",), dict(r, urteil="rot"))
    assert rot["warn"] and rot["warn_text"]


# ---- Luecken aus Mutation Testing, dritte Runde (intern#209) ----

from i18n import _t  # noqa: E402

_OK = {"stufe1": True, "urteil": "gruen", "type": "Patter", "read_as": []}


def test_engine_fehlt_eigener_text():
    assert flow_info.engine_missing({"error": "engine_missing"})
    assert not flow_info.engine_missing({"error": "BrokenPipeError: x"})
    info = flow_info.detail_info(("Dosado",), {"error": "engine_missing"})
    assert info == {"warn": True, "warn_text": _t("sf_engine_missing")}
    leer = flow_info.detail_info(("Dosado",), {"error": None})
    assert leer["warn_text"] == _t("seq_flow_warn_engine").format(error="")


def test_abbruch_zeilennummer_und_rand_der_call_liste():
    calls = ("Dosado", "Swing")
    for fc, line, text in ((1, 2, "Swing"), (2, 3, ""), (None, "?", "")):
        lines, strong = flow_info.hint_lines(dict(_OK, stufe1=False, fail_card=fc), calls)
        assert strong
        assert lines == [_t("sf_hint_abbruch").format(line=line, text=text)]


def test_rot_mit_und_ohne_typ():
    lines, strong = flow_info.hint_lines(dict(_OK, urteil="rot", type="Singer"), ())
    assert strong and lines == [_t("sf_hint_rot").format(type="Singer")]
    lines, _ = flow_info.hint_lines(dict(_OK, urteil="rot", type=None), ())
    assert lines == [_t("sf_hint_rot").format(type="")]


def test_strittig_warnt():
    lines, strong = flow_info.hint_lines(dict(_OK, urteil="strittig"), ())
    assert strong is True and lines == [_t("sf_hint_strittig")]


def test_ergaenzte_bedeutungen_hoechstens_sechs_mit_zeilennummer():
    read_as = [{"card": i, "text": f"Call {i}", "kind": "kontext", "meaning": True}
               for i in range(8)]
    lines, strong = flow_info.hint_lines(dict(_OK, read_as=read_as), ())
    assert not strong
    kind = _t("sf_kind_kontext")
    assert lines == [_t("sf_hint_read_as").format(line=i + 1, text=f"Call {i}") + f" ({kind})"
                     for i in range(6)] + [_t("sf_hint_root")]


def test_detail_info_werte_und_warntext():
    r = dict(_OK, urteil="rot", type=None, fail_card=3, card_beats=None, beats_total=None)
    info = flow_info.detail_info(("Dosado",), r)
    assert info["singer"] is False and info["fail_card"] == 3 and info["beats"] == []
    read_as = [{"card": 0, "text": "Heads Bend", "kind": "kontext", "meaning": True}]
    lines, _ = flow_info.hint_lines(dict(r, read_as=read_as), ())
    info = flow_info.detail_info(("Dosado",), dict(r, read_as=read_as))
    assert info["warn_text"] == "\n".join(lines) and len(lines) == 3
