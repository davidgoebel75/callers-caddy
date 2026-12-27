"""SkinManager: fehlende skin.json-Schluessel kommen aus dem default-Skin (intern#107)."""
import json
import os
import re

from skin_manager import SkinManager

SRC_SKINS = os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(__file__))), "src", "skins")


def _write_skin(root, name, colors, qss, font_size=None):
    d = root / "skins" / name
    d.mkdir(parents=True)
    data = {"colors": colors}
    if font_size:
        data["font_size"] = font_size
    (d / "skin.json").write_text(json.dumps(data), encoding="utf-8")
    (d / "skin.qss").write_text(qss, encoding="utf-8")


def test_fehlender_schluessel_kommt_aus_default(tmp_path):
    _write_skin(tmp_path, "default", {"a": "#111111", "b": "#222222"}, "", "14px")
    _write_skin(tmp_path, "alt", {"a": "#aaaaaa"}, "X{color:{{a}};border:{{b}};}")
    mgr = SkinManager(str(tmp_path))
    assert mgr.load("alt")
    assert mgr.get_stylesheet() == "X{color:#aaaaaa;border:#222222;}"
    assert mgr.color("b") == "#222222"
    assert mgr.font_size == "14px"


def test_eigener_wert_schlaegt_default(tmp_path):
    _write_skin(tmp_path, "default", {"a": "#111111"}, "")
    _write_skin(tmp_path, "alt", {"a": "#aaaaaa"}, "{{a}}", "12px")
    mgr = SkinManager(str(tmp_path))
    assert mgr.load("alt")
    assert mgr.get_stylesheet() == "#aaaaaa"
    assert mgr.font_size == "12px"


def test_ohne_default_skin_kein_absturz(tmp_path):
    _write_skin(tmp_path, "alt", {"a": "#aaaaaa"}, "{{a}}")
    mgr = SkinManager(str(tmp_path))
    assert mgr.load("alt")
    assert mgr.get_stylesheet() == "#aaaaaa"


def test_mitgelieferte_skins_haben_alle_qss_platzhalter():
    """Jeder mitgelieferte Skin loest seine skin.qss vollstaendig auf."""
    mgr = SkinManager(os.path.dirname(SRC_SKINS))
    for name in mgr.list_skins():
        assert mgr.load(name), name
        rest = re.findall(r"\{\{\w+\}\}", mgr.get_stylesheet())
        assert not rest, f"{name}: {rest}"
        # Mitgelieferte Skins setzen success_text selbst (nicht nur via Fallback)
        with open(os.path.join(SRC_SKINS, name, "skin.json"), encoding="utf-8") as f:
            assert "success_text" in json.load(f)["colors"], name


def _skin_with_fonts(root, *names, qss="{{a}}"):
    _write_skin(root, "eigener", {"a": "#aaaaaa"}, qss)
    fonts = root / "skins" / "eigener" / "fonts"
    fonts.mkdir()
    for name in names:
        (fonts / name).write_bytes(b"keine Schrift")
    return SkinManager(str(root))


def test_font_files_nur_schriften(tmp_path):
    mgr = _skin_with_fonts(tmp_path, "b.ttf", "a.OTF", "lizenz.txt")
    assert mgr.font_files() == []   # noch kein Skin geladen
    assert mgr.load("eigener")
    assert [os.path.basename(p) for p in mgr.font_files()] == ["a.OTF", "b.ttf"]


def test_font_files_ohne_ordner_leer(tmp_path):
    _write_skin(tmp_path, "alt", {"a": "#aaaaaa"}, "")
    mgr = SkinManager(str(tmp_path))
    assert mgr.load("alt")
    assert mgr.font_files() == []


def test_skin_wechsel_meldet_schrift_vor_dem_stylesheet_einmal_an(
        qapp, tmp_path, monkeypatch):
    """Ueber den echten Weg in main.py: Das QSS nennt nur den Familiennamen,
    ohne Anmeldung ersetzt Qt ihn still."""
    from unittest.mock import MagicMock

    from PySide6.QtGui import QFontDatabase

    import main
    import ui_helpers
    _write_skin(tmp_path, "default", {"a": "#111111"}, "QLabel { color: {{a}}; }")
    qss = 'QLabel { font-family: "Testschrift"; }'
    mgr = _skin_with_fonts(tmp_path, "test.ttf", qss=qss)
    calls = []

    def add(path):
        calls.append((os.path.basename(path), qapp.styleSheet() == qss))
        return 0

    monkeypatch.setattr(QFontDatabase, "addApplicationFont", add)
    monkeypatch.setattr(ui_helpers, "_registered_fonts", set())
    window = MagicMock()
    window.skin_mgr = mgr
    before = qapp.styleSheet()
    try:
        for name in ("eigener", "default", "eigener"):
            assert main.P29MainWindow._apply_skin(window, name)
        assert qapp.styleSheet() == qss
    finally:
        qapp.setStyleSheet(before)
    assert calls == [("test.ttf", False)]


def test_kaputte_schrift_verhindert_skin_nicht(qapp, tmp_path, capsys):
    from unittest.mock import Mock

    from ui_helpers import apply_skin_stylesheet
    mgr = _skin_with_fonts(tmp_path, "kaputt.ttf")
    assert mgr.load("eigener")
    app = Mock()
    apply_skin_stylesheet(app, mgr)
    app.setStyleSheet.assert_called_once_with("#aaaaaa")
    assert "kaputt.ttf" in capsys.readouterr().out


def test_main_setzt_skins_nur_ueber_den_helfer():
    """Deckt auch den Programmstart in main() ab, der im Test nicht laeuft."""
    with open(os.path.join(os.path.dirname(SRC_SKINS), "main.py"), encoding="utf-8") as f:
        source = f.read()
    assert "get_stylesheet()" not in source
    assert source.count("apply_skin_stylesheet(app, skin_mgr)") == 2


def test_section_radius_aus_dem_skin_sonst_4px(qapp, keep, tmp_path):
    from ui_helpers import SectionBarWidget
    _write_skin(tmp_path, "alt", {}, "")
    _write_skin(tmp_path, "rund", {"section_radius": "12px"}, "")
    mgr = SkinManager(str(tmp_path))
    assert mgr.load("alt")
    bar = keep(SectionBarWidget(skin_mgr=mgr))
    assert all("border-radius: 4px;" in b.styleSheet() for b in bar._buttons)
    assert mgr.load("rund")
    bar.update_colors()
    assert all("border-radius: 12px;" in b.styleSheet() for b in bar._buttons)
