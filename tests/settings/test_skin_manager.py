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


def test_font_files_nur_schriften(tmp_path):
    _write_skin(tmp_path, "alt", {"a": "#aaaaaa"}, "")
    mgr = SkinManager(str(tmp_path))
    assert mgr.load("alt")
    assert mgr.font_files() == []
    fonts = tmp_path / "skins" / "alt" / "fonts"
    fonts.mkdir()
    for name in ("b.ttf", "a.OTF", "lizenz.txt"):
        (fonts / name).write_bytes(b"")
    assert [os.path.basename(p) for p in mgr.font_files()] == ["a.OTF", "b.ttf"]


def test_skin_wechsel_meldet_schrift_einmal_an(qapp, monkeypatch):
    """Ueber den echten Weg in main.py: Das QSS nennt nur den Familiennamen,
    ohne Anmeldung ersetzt Qt ihn still."""
    from unittest.mock import MagicMock

    from PySide6.QtGui import QFontDatabase

    import main
    import ui_helpers
    real, ids = QFontDatabase.addApplicationFont, []

    def add(path):
        ids.append(real(path))
        return ids[-1]

    monkeypatch.setattr(QFontDatabase, "addApplicationFont", add)
    monkeypatch.setattr(ui_helpers, "_registered_fonts", set())
    window = MagicMock()
    window.skin_mgr = SkinManager(os.path.dirname(SRC_SKINS))
    before = qapp.styleSheet()
    try:
        for name in ("sternenschiff", "default", "sternenschiff"):
            assert main.P29MainWindow._apply_skin(window, name)
        assert '"Antonio"' in qapp.styleSheet()
    finally:
        qapp.setStyleSheet(before)
    assert len(ids) == 1
    assert QFontDatabase.applicationFontFamilies(ids[0]) == ["Antonio"]


def test_kaputte_schrift_verhindert_skin_nicht(qapp, tmp_path):
    from unittest.mock import Mock

    from ui_helpers import apply_skin_stylesheet
    _write_skin(tmp_path, "alt", {"a": "#aaaaaa"}, "{{a}}")
    fonts = tmp_path / "skins" / "alt" / "fonts"
    fonts.mkdir()
    (fonts / "kaputt.ttf").write_bytes(b"keine Schrift")
    mgr = SkinManager(str(tmp_path))
    assert mgr.load("alt")
    app = Mock()
    apply_skin_stylesheet(app, mgr)
    app.setStyleSheet.assert_called_once_with("#aaaaaa")


def test_main_setzt_skins_nur_ueber_den_helfer():
    """Deckt auch den Programmstart in main() ab, der im Test nicht laeuft."""
    with open(os.path.join(os.path.dirname(SRC_SKINS), "main.py"), encoding="utf-8") as f:
        source = f.read()
    assert "get_stylesheet()" not in source
    assert source.count("apply_skin_stylesheet(app, skin_mgr)") == 2
