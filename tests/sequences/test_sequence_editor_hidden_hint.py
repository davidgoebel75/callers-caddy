"""Sequenz-Editor: Rueckfrage zur Zuordnung und Hinweis "ausgeblendet" (intern#219).

Support-Fall: Eine Nutzerin speichert "Heads Pass Thru and Half Sashay", lehnt
die Rueckfrage ab (sie glaubte, CC wolle ihren Text korrigieren) und findet die
Sequenz danach nicht: ohne Zuordnung ist sie in der Liste ausgeblendet.

- Die Rueckfrage sagt, dass der Text bleibt und nur die Zuordnung gesetzt wird.
- Nach dem Speichern nennt die Meldung die Zeilen ohne Zuordnung und die Wege
  zur Sequenz, ausser die Liste zeigt ausgeblendete dauerhaft.
- Die Duplikat-Pruefung sagt dazu, wenn die gefundene Sequenz ausgeblendet ist.

Rueckfrage und Meldungen sind durch Rekorder ersetzt (exec wuerde blockieren).
"""
import html
from types import SimpleNamespace

import pytest
from PySide6.QtCore import QCoreApplication, QEvent
from PySide6.QtWidgets import QComboBox, QMessageBox, QPlainTextEdit, QPushButton, QWidget

from i18n import _t


FALL = "Heads Pass Thru and Half Sashay"   # Zeile aus dem Support-Fall
SWING_THRU = "call_swing_thru"


@pytest.fixture
def db(keep, tmp_path):
    from song_db import SongDatabase

    return keep(SongDatabase(str(tmp_path / "t.db")))


@pytest.fixture
def meldungen(monkeypatch):
    """Rekorder fuer Rueckfrage (QMessageBox.exec), information und warning;
    ``antwort["knopf"]`` beantwortet die Rueckfrage."""
    import sequences_widget

    log = {"frage": [], "info": [], "warnung": []}
    antwort = {"knopf": QMessageBox.No}

    def _exec(box):
        log["frage"].append(box.text())
        return antwort["knopf"]

    monkeypatch.setattr(sequences_widget.QMessageBox, "exec", _exec)
    monkeypatch.setattr(sequences_widget.QMessageBox, "information",
                        lambda _p, _t, text, *a, **k: log["info"].append(text))
    monkeypatch.setattr(sequences_widget.QMessageBox, "warning",
                        lambda _p, _t, text, *a, **k: log["warnung"].append(text))
    return log, antwort


@pytest.fixture
def editor(keep, db):
    """Editor mit den Zeilen ``zeilen`` und Typ; ``zeigt_dauerhaft`` ist die
    Antwort der Liste auf keeps_hidden_shown (None = nicht uebergeben)."""
    import sequences_widget

    def _make(zeilen, zeigt_dauerhaft=None):
        kw = {}
        if zeigt_dauerhaft is not None:
            kw["keeps_hidden_shown"] = lambda: zeigt_dauerhaft
        dlg = keep(sequences_widget.SequenceEditorDialog(db, **kw))
        dlg.findChild(QPlainTextEdit).setPlainText("\n".join(zeilen))
        dlg.findChild(QComboBox).setCurrentText("Singing Call")
        return dlg

    return _make


def _knopf(dlg, key):
    (b,) = [b for b in dlg.findChildren(QPushButton) if b.text() == _t(key)]
    return b


# ---------------------------------------------------------- Rueckfrage --

def test_rueckfrage_sagt_text_bleibt_nur_zuordnung(editor, meldungen):
    log, _antwort = meldungen
    dlg = editor([FALL])
    _knopf(dlg, "seq_editor_btn_save").click()
    (frage,) = log["frage"]
    assert frage.startswith(_t("seq_editor_save_suggestions_one"))
    # Kern der Anforderung, in jeder Sprache: Text bleibt, nur Zuordnung
    for lang, teil in (("de", "Dein Text bleibt"), ("en", "Your text stays"),
                       ("ja", "変わりません")):
        assert teil in _texte("seq_editor_save_suggestions_one")[lang]
        assert teil in _texte("seq_editor_save_suggestions")[lang]


def _texte(key):
    import json
    import os

    import i18n
    pfad = os.path.join(os.path.dirname(i18n.__file__), "translations.json")
    with open(pfad, encoding="utf-8") as f:
        return json.load(f)[key]


# --------------------------------------------------- Hinweis Speichern --

def test_nein_und_speichern_nennt_zeile_und_weg(editor, meldungen, db):
    log, _antwort = meldungen
    dlg = editor([FALL])
    _knopf(dlg, "seq_editor_btn_save").click()
    (text,) = log["info"]
    assert html.escape(FALL) in text
    assert _t("seq_editor_saved_hidden") in text
    assert _t("ctx_show_hidden_sequences") in text
    assert db.get_unmapped_call_texts_of_sequence(1) == [FALL]   # wirklich gespeichert


def test_kein_hinweis_wenn_liste_ausgeblendete_dauerhaft_zeigt(editor, meldungen):
    log, _antwort = meldungen
    dlg = editor([FALL], zeigt_dauerhaft=True)
    _knopf(dlg, "seq_editor_btn_save").click()
    assert log["info"] == [_t("seq_editor_saved")]


def test_hinweis_auch_bei_kurzem_einblenden_nach_dem_speichern(editor, meldungen):
    # Das Einblenden durch _after_save endet beim naechsten Filterwechsel
    log, _antwort = meldungen
    dlg = editor([FALL], zeigt_dauerhaft=False)
    _knopf(dlg, "seq_editor_btn_save").click()
    assert _t("seq_editor_saved_hidden") in log["info"][0]


def test_voll_zugeordnet_wie_bisher(editor, meldungen, db):
    log, _antwort = meldungen
    db.set_call_text_figures("Swing Thru", [SWING_THRU], mapped_by="manual")
    dlg = editor(["Swing Thru"], zeigt_dauerhaft=False)
    _knopf(dlg, "seq_editor_btn_save").click()
    assert log["frage"] == []
    assert log["info"] == [_t("seq_editor_saved")]


def test_spitze_klammern_im_call_text_bleiben_text(editor, meldungen):
    log, _antwort = meldungen
    zeile = "Heads <Blorp> & Zzqx"
    dlg = editor([zeile])
    _knopf(dlg, "seq_editor_btn_save").click()
    text = log["info"][0]
    assert "&lt;Blorp&gt; &amp; Zzqx" in text
    assert "<Blorp>" not in text


def test_viele_zeilen_werden_gekuerzt(editor, meldungen):
    log, _antwort = meldungen
    zeilen = [f"Zzqx Blorp {i}" for i in range(13)]
    dlg = editor(zeilen)
    _knopf(dlg, "seq_editor_btn_save").click()
    text = log["info"][0]
    assert "Zzqx Blorp 9" in text and "Zzqx Blorp 10" not in text
    assert html.escape(_t("seq_editor_save_suggestions_more", count=3)) in text


def test_eine_zeile_zu_viel_steht_ganz_da(editor, meldungen):
    """Review #231: wie die Rueckfrage erst ab zwei ueberzaehligen Zeilen
    kuerzen; "... und 1 weitere" waere so lang wie die Zeile selbst."""
    log, _antwort = meldungen
    zeilen = [f"Zzqx Blorp {i}" for i in range(11)]
    dlg = editor(zeilen)
    _knopf(dlg, "seq_editor_btn_save").click()
    text = log["info"][0]
    assert "Zzqx Blorp 10" in text
    assert html.escape(_t("seq_editor_save_suggestions_more", count=1)) not in text


def test_hinweis_nennt_die_aktuellen_beschriftungen(editor, meldungen):
    """Review #231: die Beschriftungen kommen aus ihren eigenen Keys."""
    log, _antwort = meldungen
    dlg = editor(["Zzqx Blorp"])
    _knopf(dlg, "seq_editor_btn_save").click()
    text = log["info"][0]
    for key in ("ctx_show_hidden_sequences",
                "setting_label_sequences_hidden_sequences_mode",
                "hidden_sequences_mode_always"):
        assert html.escape(_t(key)) in text
    assert "{" not in text


# ------------------------------------------------------------ Duplikat --

def test_duplikat_meldung_nennt_ausgeblendet(editor, meldungen, db):
    log, _antwort = meldungen
    db.insert_sequence([FALL], seq_type="Singing Call")
    dlg = editor([FALL], zeigt_dauerhaft=False)
    _knopf(dlg, "seq_editor_btn_dup").click()
    (text,) = log["warnung"]
    assert html.escape(_t("seq_editor_dup_found", id=1)) in text
    assert html.escape(_t("seq_editor_dup_hidden", show_hidden=_t("ctx_show_hidden_sequences"))) in text


def test_duplikat_ohne_ausblenden_ohne_zusatz(editor, meldungen, db):
    log, _antwort = meldungen
    db.set_call_text_figures("Swing Thru", [SWING_THRU], mapped_by="manual")
    db.insert_sequence(["Swing Thru"], seq_type="Singing Call")
    dlg = editor(["Swing Thru"])
    _knopf(dlg, "seq_editor_btn_dup").click()
    (text,) = log["warnung"]
    assert html.escape(_t("seq_editor_dup_hidden", show_hidden=_t("ctx_show_hidden_sequences"))) not in text


# ------------------------------------------- Zustand der Liste, main --

def test_liste_meldet_nur_dauerhaftes_einblenden(keep, db):
    from sequences_widget import SequencesWidget

    w = keep(SequencesWidget(db))
    assert not w.keeps_hidden_shown
    w.show_hidden_sequences()              # wie _after_save: bis zum Filterwechsel
    assert not w.keeps_hidden_shown
    w.show_hidden_sequences(keep=True)     # Rechtsklick
    assert w.keeps_hidden_shown
    w.hide_unmapped_sequences()
    assert not w.keeps_hidden_shown
    w.set_including_hidden(True)           # Stufe "Immer anzeigen"
    assert w.keeps_hidden_shown


def test_main_fragt_die_liste_nach_dem_speichern(keep, db, monkeypatch):
    """Echte _on_sequence_editor: der Editor bekommt keeps_hidden_shown, das
    den aktuellen Zustand der Sequenzliste liest."""
    import main

    gefragt = []

    class _Dialog(main.SequenceEditorDialog):
        def exec(self):
            liste.keeps_hidden_shown = True
            gefragt.append(self._keeps_hidden_shown())
            liste.keeps_hidden_shown = False
            gefragt.append(self._keeps_hidden_shown())
            return 0

    monkeypatch.setattr(main, "SequenceEditorDialog", _Dialog)

    class _Haupt(QWidget):
        _on_sequence_editor = main.P29MainWindow._on_sequence_editor

    win = keep(_Haupt())
    win.db = db
    win.dock_sequences = SimpleNamespace(raise_=lambda: None)
    liste = win.sequences_widget = SimpleNamespace(keeps_hidden_shown=None)
    win._on_sequence_editor()
    QCoreApplication.sendPostedEvents(None, QEvent.DeferredDelete)
    assert gefragt == [True, False]
