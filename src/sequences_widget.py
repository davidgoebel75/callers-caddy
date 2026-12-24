"""Sequenzen-UI fuer Callers Caddy (BL-201, aus main.py ausgelagert).

Enthaelt Sequenz-Ansicht/-Verwaltung, Import- und Editor-Dialoge sowie den
Call-Mapping-Dialog. Zirkelfrei: keine Rueckbezuege auf main.py.
"""

import contextlib
import html
import os
import random

from PySide6.QtWidgets import (
    QApplication, QWidget, QBoxLayout, QHBoxLayout, QVBoxLayout,
    QPushButton, QLabel, QFileDialog, QGroupBox,
    QFrame, QCheckBox, QLineEdit, QFormLayout,
    QTableWidget, QTableWidgetItem, QHeaderView, QComboBox,
    QMessageBox, QDialog, QMenu, QAbstractItemView,
    QTextBrowser, QTextEdit, QPlainTextEdit, QListWidget, QListWidgetItem,
    QDialogButtonBox, QToolButton, QScrollArea, QRadioButton, QButtonGroup,
)
from PySide6.QtCore import Qt, QTimer, QEvent, QObject, QByteArray
from PySide6.QtGui import (
    QIcon, QColor, QSyntaxHighlighter, QTextCharFormat,
    QAction, QActionGroup, QFont, QFontMetrics, QKeySequence, QShortcut,
    QPainter, QPixmap,
)

from song_db import SongDatabase
from song_db_sequences import calls_to_json
import sequence_import as seq_import
from i18n import _t
import program_selection
from caddy.beats import calc as beat_calc, sequence as beat_seq
from ui_helpers import mark_toggle, owned_dialog, tinted_icon, widen_combo_popup
from zoom_wheel import install_ctrl_wheel_zoom
from perf import perf_start, perf_log, perf_split
from sequence_mapper import (CallMatcher as _CallMatcher, figure_set_lookups,
                             fuzzy_suggest_cache, optimize_groups, suggestion_differs,
                             suggest_figure_set)
from caddy.sequences.sequence_filter import SequenceFilter, value_counts
from caddy.sequences.value_list import ValueList
from caddy.settings import ini_keys

# intern#164: Etiketten im Sequenz-Detail (INI sequences/detail_labels)
LABEL_OFF, LABEL_INLINE, LABEL_BELOW = "off", "inline", "below"
LABEL_MODES = (LABEL_OFF, LABEL_INLINE, LABEL_BELOW)

# intern#164: Ampel der Beat-Summe bei Singern (Kopfzeile Sequenz-Detail):
# Skin-Schluessel und Ersatzfarbe; gelb hat keinen Skin-Schluessel.
_LIGHT_COLORS = {beat_calc.GREEN: ("success", "#22c55e"), beat_calc.YELLOW: (None, "#eab308"),
                 beat_calc.RED: ("warning", "#ef4444"),
                 beat_calc.NEUTRAL: ("text_dim", "#999999")}


class _ComboClickToOpen(QObject):
    """Event-Filter: Klick ins editierbare Combo oeffnet die Auswahlliste.

    Editierbare QComboBox oeffnen ihr Popup sonst NUR ueber den schmalen
    Dropdown-Pfeil (ein Klick ins Textfeld setzt nur den Cursor). Das wirkt wie
    ein kaputtes/leeres Feld. Damit oeffnet ein Klick irgendwo ins Feld die
    Liste — wie bei nicht-editierbaren Combos; Tippen zum Suchen bleibt moeglich.
    """

    def __init__(self, combo):
        super().__init__(combo)
        self._combo = combo

    def eventFilter(self, obj, event):
        if (event.type() == QEvent.MouseButtonPress
                and not self._combo.view().isVisible()):
            # Klick kommt beim QLineEdit an, nicht bei der Combobox — der
            # App-Filter im Hauptfenster verbreitert hier also nicht
            widen_combo_popup(self._combo)
            self._combo.showPopup()
            return True
        return super().eventFilter(obj, event)


def install_combo_click_to_open(combo):
    """Macht ein editierbares QComboBox per Klick ins Feld aufklappbar."""
    line_edit = combo.lineEdit()
    if line_edit is not None:
        combo._click_to_open = _ComboClickToOpen(combo)  # Referenz halten
        line_edit.installEventFilter(combo._click_to_open)


class SequenceViewWidget(QWidget):
    """Sequenz-Detail-Ansicht als QWidget für QDockWidget-Integration.

    Zeigt eine einzelne Sequenz mit Auto-Zoom und Vor/Zurück-Navigation.
    Wird von SequencesWidget über on_open_detail gesteuert.
    """

    def __init__(self, db, skin_mgr=None, session=None, settings=None):
        super().__init__()
        self._db = db
        self._skin_mgr = skin_mgr
        # intern#164: Etiketten (Programm, Beats) aus / hinter / unter dem Call,
        # per Rechtsklick umschaltbar, in der INI gemerkt (ohne settings: Standard)
        self._settings = settings
        mode = (ini_keys.get(settings, ini_keys.SEQ_DETAIL_LABELS) if settings is not None
                else ini_keys.default(ini_keys.SEQ_DETAIL_LABELS))
        self._label_mode = (mode if mode in LABEL_MODES
                            else ini_keys.default(ini_keys.SEQ_DETAIL_LABELS))
        self._line_calls = []   # Textzeile -> Index in _calls (Zeile unter dem Call)
        self._seq_ids = []
        self._current_idx = 0
        self._calls = []
        # intern#263: Calls (mit Teaching-Orders), Typ und Schwierigkeit der
        # Sequenzen der Liste, beim Setzen der Liste auf einmal gelesen. Der
        # Wechsel (Weiter, Dynamic Lyrics) liest dann nicht mehr ca. 12-mal aus
        # der DB; das kostete waehrend der Wiedergabe bis zu einige 100 ms,
        # weil jede Abfrage den GIL abgibt. Gilt fuer _details_ver.
        self._details = {}
        self._details_ver = None
        self._labels = None   # Band -> Programmname, mit dem Speicher verworfen
        # intern#268: liest den Speicher im Hintergrund (set_prefetch_worker)
        self._prefetch = None
        self._prefetch_token = 0
        # intern#176: Baender der Tanzprogramm-Wahl fuer das Programm-Etikett
        # hinter jedem Call (None = keine Wahl, z. B. im Beispiel-Betrachter).
        self._program_bands = None
        # intern#142: Tanzprogramm-Wahl aus der aktuellen Sitzung (ohne: keine Wahl)
        self._session = session
        if session is not None:
            self._program_bands = program_selection.bands_for(
                db.get_all_dance_programs(), session.program_ids)
            session.program_ids_changed.connect(self._on_program_ids_changed)
        # BL-182: Zufalls-Modus (Würfel). Wenn aktiv, springt „Weiter" (Button,
        # Pfeiltaste, Dynamic-Lyrics-advance) zu einer zufälligen anderen Sequenz
        # aus der aktuell gefilterten Liste — Ziehen ohne Zurücklegen. Das
        # Session-Gedächtnis merkt sich bereits gezeigte Sequenz-IDs; ist der
        # Pool erschöpft, wird er STILL (ohne Meldung) erneuert.
        self._random_mode = False
        self._seen_ids = set()
        self.on_add_to_notes = None   # callback(seq_id)
        self.on_edit_sequence = None  # callback(seq_id) → Editor oeffnen
        self.on_delete_sequence = None  # callback(seq_id) → Sequenz loeschen
        # intern#177: callback(call_texts) → Call-Mapping mit Fokus. Nur im Dock
        # gesetzt; der Beispiel-Betrachter des Call-Mappings bleibt ohne Eintrag.
        self.on_open_call_mapping = None
        # intern#247: callback(index) -> Square Flow tanzt diese Kartenzeile.
        # Nur im Dock gesetzt; None = Klick tut nichts (wie bisher).
        self.on_call_clicked = None
        self._seq_type = ""
        # intern#247: Ergebnis von Square Flow fuer die gezeigte Sequenz (Takte,
        # Warnung) und die gerade getanzte Zeile; None/-1 = nichts anzeigen.
        self._flow = None
        self._flow_line = -1
        # intern#164: Beats nach CALLERLAB je Zeile und Summe (caddy.beats.sequence);
        # Tabelle einmal aus der DB, Figuren je Sequenz.
        self._beats = None
        self._beat_table = None
        self._beat_figures = ((), {})
        self._html_font = 14
        self.on_open_taminations = None   # callback() -> Browser mit Taminations
        # BL-173: Callback, wenn sich die Sequenzliste aendert (fuer das Gating
        # des Dynamic-Lyrics-Buttons im Lyrics-Widget).
        self.on_sequences_changed = None
        # BL-173: Callback, wenn sich die AKTUELL gezeigte Sequenz aendert
        # (Auto-Blaettern durch Dynamic Lyrics oder Nutzer-Navigation). Das
        # Lyric-Widget spiegelt daraufhin die neue Sequenz.
        self.on_current_sequence_changed = None
        self.setMinimumWidth(200)
        self.setMinimumHeight(100)
        self._build_ui()

    def _text_color(self) -> str:
        if self._skin_mgr:
            return self._skin_mgr.color("text", "#f0f0f0")
        return "#f0f0f0"

    def _skin_color(self, key, fallback):
        return self._skin_mgr.color(key, fallback) if self._skin_mgr and key else fallback

    def _header_style(self, size=None):
        """StyleSheet der Kopfzeile. Mit Selektor, damit der Tooltip (ein QLabel) weder
        die grosse Schrift noch die Textfarbe erbt (Review #194)."""
        font = f" font-size: {size}px;" if size else ""
        return f"QLabel#seqHeader {{ color: {self._text_color()};{font} }}"

    def _build_ui(self):
        layout = QVBoxLayout(self)
        layout.setSpacing(8)
        layout.setContentsMargins(8, 8, 8, 8)

        # BL-189: Header-Zeile mit Sequenz-Typ und Schwierigkeit der aktuell
        # gezeigten Sequenz. Zeigt auf einen Blick, um was fuer eine Sequenz es
        # sich handelt — auch ohne aktiven Filter im Sequenzen-Widget.
        self._lbl_header = QLabel()
        self._lbl_header.setObjectName("seqHeader")
        self._lbl_header.setAlignment(Qt.AlignCenter)
        # intern#164: Ampelpunkt farbig -> Rich Text (Text wird escaped)
        self._lbl_header.setTextFormat(Qt.RichText)
        # Farbe per StyleSheet, Schriftgroesse per QFont (wird in
        # _recalc_header_font dynamisch an die Breite angepasst).
        self._lbl_header.setStyleSheet(self._header_style())
        self._header_text = ""
        layout.addWidget(self._lbl_header)

        # QTextEdit: Qt handhabt Wrapping, Zeilenhoehe und Unterlaengen korrekt
        self._text_edit = QTextEdit()
        self._text_edit.setReadOnly(True)
        self._text_edit.setFrameShape(QFrame.NoFrame)
        self._text_edit.setVerticalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self._text_edit.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        # intern#177: Rechtsklick auf einen Call-Text -> Call-Mapping
        self._text_edit.setContextMenuPolicy(Qt.CustomContextMenu)
        self._text_edit.customContextMenuRequested.connect(self._on_text_context_menu)
        # intern#247: Linksklick auf eine Zeile -> Square Flow (on_call_clicked)
        self._text_edit.viewport().installEventFilter(self)
        layout.addWidget(self._text_edit, 1)

        nav_layout = QHBoxLayout()
        _NAV_H = 40  # Einheitliche Hoehe fuer alle Nav-Buttons

        self._btn_prev = QPushButton("◀")
        self._btn_prev.setFixedSize(44, _NAV_H)
        self._btn_prev.setStyleSheet("font-size: 16px; padding: 0px;")
        self._btn_prev.setToolTip(_t("seq_nav_prev_tooltip"))
        self._btn_prev.clicked.connect(self._on_prev)

        self._lbl_pos = QLabel()
        self._lbl_pos.setAlignment(Qt.AlignCenter)
        self._lbl_pos.setStyleSheet(f"font-size: 12px; color: {self._text_color()};")

        # BL-182: Würfel-Toggle. Ist er aktiv, springt „Weiter" zu einer
        # zufälligen passenden Sequenz statt zur nächsten in der Reihenfolge.
        self._btn_random = QPushButton("🎲")
        self._btn_random.setFixedSize(44, _NAV_H)
        mark_toggle(self._btn_random, active=True)
        # Nur Groesse/Font inline; die Aktiv-Faerbung (gruen) kommt themebar
        # ueber die QSS-Regel [activeState="true"]:checked (Skin-Token success),
        # damit alle Aktiv-Toggles dieselbe Farbe teilen (Gestaltprinzip).
        self._btn_random.setStyleSheet(
            "QPushButton { font-size: 16px; padding: 0px; }")
        self._btn_random.setToolTip(_t("seq_nav_random_tooltip"))
        self._btn_random.toggled.connect(self._on_random_toggled)

        self._btn_next = QPushButton("▶")
        self._btn_next.setFixedSize(44, _NAV_H)
        self._btn_next.setStyleSheet("font-size: 16px; padding: 0px;")
        self._btn_next.setToolTip(_t("seq_nav_next_tooltip"))
        self._btn_next.clicked.connect(self._on_next)

        self._btn_to_notes = QPushButton(_t("btn_to_notes"))
        self._btn_to_notes.setFixedHeight(_NAV_H)
        self._btn_to_notes.setToolTip(_t("btn_to_notes_tooltip_seq"))
        self._btn_to_notes.clicked.connect(self._on_to_notes)

        self._btn_edit = QPushButton(_t("seq_edit_change_btn"))
        self._btn_edit.setFixedHeight(_NAV_H)
        self._btn_edit.setToolTip(_t("seq_editor_edit_tooltip"))
        self._btn_edit.clicked.connect(self._on_edit)

        self._btn_delete = QPushButton(_t("btn_delete_sequence"))
        self._btn_delete.setFixedHeight(_NAV_H)
        self._btn_delete.setToolTip(_t("btn_delete_sequence_tooltip"))
        self._btn_delete.clicked.connect(self._on_delete)

        nav_layout.addWidget(self._btn_prev)
        nav_layout.addStretch()
        nav_layout.addWidget(self._lbl_pos)
        nav_layout.addStretch()
        # intern#247: Sequenz in Taminations im Browser ansehen (nur mit Square Flow)
        self._btn_tam = QPushButton(_t("seq_tam_open_btn"))
        self._btn_tam.setFixedHeight(_NAV_H)
        self._btn_tam.setToolTip(_t("seq_tam_open_tooltip"))
        self._btn_tam.clicked.connect(
            lambda: self.on_open_taminations() if self.on_open_taminations else None)
        self._btn_tam.setVisible(False)
        # intern#247: Warnung aus Square Flow (Abbruch, rot, strittig, Engine-Fehler);
        # Klick zeigt Ursache und Verbesserungsvorschlag
        self._btn_flow_warn = QPushButton("⚠")
        self._btn_flow_warn.setFixedHeight(_NAV_H)
        self._btn_flow_warn.setToolTip(_t("seq_flow_warn_tooltip"))
        self._btn_flow_warn.clicked.connect(self._show_flow_warning)
        self._btn_flow_warn.setVisible(False)
        self._tam_allowed = False
        self._tam_online = True

        nav_layout.addWidget(self._btn_edit)
        nav_layout.addWidget(self._btn_flow_warn)
        nav_layout.addWidget(self._btn_tam)
        nav_layout.addWidget(self._btn_to_notes)
        nav_layout.addWidget(self._btn_delete)
        nav_layout.addWidget(self._btn_random)
        nav_layout.addWidget(self._btn_next)
        layout.addLayout(nav_layout)

    def set_sequence(self, db, seq_ids: list, current_idx: int):
        """Setzt neue Sequenzliste und aktuellen Index."""
        _t0 = perf_start()
        self._db = db
        self._seq_ids = seq_ids
        self._current_idx = current_idx
        self._reload_details()
        if seq_ids:
            # Knoepfe wieder an (_clear_content sperrt sie bei leerer Liste)
            self._set_actions_enabled(True)
        self._update_content()
        perf_split(f"SeqView.set_sequence: update_content (list={len(seq_ids)})", _t0)
        self._notify_sequences_changed()
        self._notify_current_sequence_changed()
        perf_log("SeqView.set_sequence: TOTAL", _t0)

    # ---- Speicher der Sequenz-Daten (intern#263) ----

    _PRELOAD_MAX = 3000   # groessere Listen: Abschnitte ab der gezeigten Sequenz
    _CHUNK = 200
    _NO_DETAIL = ((), "", "")   # Sequenz nicht (mehr) in der DB

    def set_prefetch_worker(self, worker):
        """intern#268: Hintergrund-Worker (caddy.sequences.prefetch_worker) fuer
        den Speicher. Ohne Worker liest das Detail wie bisher im Hauptthread."""
        self._prefetch = worker
        if worker is not None:
            worker.details_ready.connect(self._on_details_ready)

    def _preload_ids(self, start=None):
        """Die ganze Liste (bis _PRELOAD_MAX), sonst ein Abschnitt ab start."""
        if len(self._seq_ids) <= self._PRELOAD_MAX:
            return list(self._seq_ids)
        start = self._current_idx if start is None else start
        return self._seq_ids[start:start + self._CHUNK]

    def _reload_details(self):
        """Speicher neu fuellen, laeuft mit dem Setzen der Liste. Mit Worker
        (intern#268) liest der Hauptthread nur die gezeigte Sequenz, den Rest
        der Worker; ohne Worker alles hier (_preload_ids)."""
        self._clear_details()
        if not self._seq_ids or self._db is None:
            return
        if self._prefetch is None:
            self._load_details(self._preload_ids())
            return
        # Review #204: Version immer setzen, auch wenn der Index (noch) hinter der
        # Liste steht; sonst verwirft _on_details_ready jedes Worker-Ergebnis.
        self._details_ver = self._db.sequence_data_version()
        if self._current_idx < len(self._seq_ids):
            self._load_details([self._seq_ids[self._current_idx]])
        self._request_prefetch()

    def _request_prefetch(self, start=None):
        self._prefetch_token += 1
        self._prefetch.request_details(self._prefetch_token, self._preload_ids(start))

    def _on_details_ready(self, token, ver, found):
        """Ergebnis des Workers: nur zur zuletzt gesetzten Liste und zur Datenversion
        des Speichers; sonst verwerfen. Schon gelesene Eintraege bleiben."""
        if token != self._prefetch_token or ver != self._details_ver:
            return
        for sid, hit in found.items():
            self._details.setdefault(sid, hit)

    def _clear_details(self):
        self._details, self._details_ver, self._labels = {}, None, None

    def _load_details(self, seq_ids):
        ver = self._db.sequence_data_version()
        if ver != self._details_ver:
            self._details, self._details_ver = {}, ver
        found = self._db.get_sequence_details_many(seq_ids)
        self._details.update(found)
        # Nicht gefundene merken, damit _detail nicht jedes Mal neu fragt
        for sid in seq_ids:
            self._details.setdefault(sid, self._NO_DETAIL)

    def _detail(self, seq_id):
        """(calls, seq_type, difficulty) der Sequenz. Aus dem Speicher, solange
        sequence_data_version gleich bleibt (eine kleine Abfrage); sonst und bei
        einer Luecke der naechste Abschnitt ab hier. Der Zaehler steigt bei
        Aenderungen an sequence_calls, call_text_mappings, call_text_figures_extra
        und call_programs; damit sind auch die Views teaching_order_calls und
        call_text_figures abgedeckt. calls.canonical_name aendert sich nur
        zusammen mit call_programs (Programm-Abgleich), ist also ebenfalls
        abgedeckt (vgl. get_teaching_order_calls). Nicht abgedeckt sind
        Aenderungen nur an sequences (Typ-Migrationen in song_db_schema): die zeigt
        erst das naechste Setzen der Liste (Review #196).

        Mit Worker liest der Hauptthread nur diese eine Sequenz. Den Rest liest der
        Worker nach: bei einer Luecke in langen Listen und, seit Review #204, auch
        nach einer Datenaenderung (sonst laese der Hauptthread danach jede Sequenz
        einzeln beim Blaettern)."""
        changed = self._db.sequence_data_version() != self._details_ver
        if changed:
            self._clear_details()
        hit = self._details.get(seq_id)
        if hit is None:
            idx = self._current_idx
            if self._prefetch is None:
                self._load_details([seq_id] + self._seq_ids[idx:idx + self._CHUNK])
            else:                       # intern#268: nur diese hier, Rest im Worker
                self._load_details([seq_id])
                if changed or len(self._seq_ids) > self._PRELOAD_MAX:
                    self._request_prefetch(idx)
            hit = self._details.get(seq_id, self._NO_DETAIL)
        return hit

    def current_calls(self) -> list:
        """BL-173: Call-Zeilen der AKTUELL gezeigten Sequenz (fuer Dynamic Lyrics).
        Nutzt den bereits geladenen Cache self._calls — kein DB-Zugriff."""
        return [c[1] for c in self._calls if c and len(c) > 1 and c[1]]

    def advance(self):
        """BL-173: Blaettert eine Sequenz weiter (wie der Weiter-Button). Wird von
        Dynamic Lyrics an jeder Figuren-Teil-Grenze aufgerufen.

        BL-182: Ist der Würfel-Modus aktiv, wird stattdessen zu einer zufälligen
        passenden Sequenz gesprungen (Ziehen ohne Zurücklegen, stille Pool-
        Erneuerung). Im normalen Modus passiert am Listenende nichts mehr.
        """
        if not self._seq_ids:
            return
        if self._random_mode:
            self._go_random()
            return
        if self._current_idx >= len(self._seq_ids) - 1:
            return
        self._current_idx += 1
        self._update_content()
        self._notify_current_sequence_changed()

    def _notify_sequences_changed(self):
        if callable(self.on_sequences_changed):
            try:
                self.on_sequences_changed()
            except Exception:
                pass

    def _notify_current_sequence_changed(self):
        """BL-173: Schnittstelle → Lyric-Widget: die gezeigte Sequenz hat sich
        geaendert (Auto-Blaettern oder Nutzer-Navigation)."""
        if callable(self.on_current_sequence_changed):
            try:
                self.on_current_sequence_changed()
            except Exception:
                pass

    def _make_html(self, font_size: int) -> str:
        """Rendert Calls als HTML mit gegebener Schriftgrösse.

        Nutzt <br> statt Block-Elemente, damit Qt kein extra Inter-Block-Spacing einfuegt.
        """
        badge_size = max(9, min(11, font_size // 4))
        # Optionaler Treffer-Highlight: nur gesetzt, wenn das Widget als
        # "Beispiel-Betrachter" (Call-Mapping -> Beispiel zeigen) genutzt wird.
        # Der normale Dock setzt das Attribut nie -> keine Verhaltensaenderung.
        self._html_font = font_size
        hl = getattr(self, "_highlight_text", None)
        # intern#164: Beats nach CALLERLAB im grauen Etikett hinter dem Call,
        # bei dynamischen Calls dazu der Wert aus Square Flow ("SF n"), bei
        # Abweichung >= 2 Beats ein Warnzeichen. intern#247: getanzte Zeile
        # hinterlegt, Abbruchzeile rot.
        flow = self._flow or {}
        lines = self._beats.lines if self._beats else ()
        fail = flow.get("fail_card")
        warn_col = self._skin_color("warning", "#ef4444")
        badge_style = (f"font-size:{badge_size}px;color:{self._skin_color('text_dim', '#aaaaaa')};"
                       f"border:1px solid {self._skin_color('border', '#666666')};"
                       f"padding:1px 3px;border-radius:2px;")
        line_bg = (self._skin_mgr.color("selection_bg", "#0067c0")
                   if self._skin_mgr else "#0067c0")
        line_fg = (self._skin_mgr.color("selection_text", "#ffffff")
                   if self._skin_mgr else "#ffffff")
        mode = self._label_mode
        parts = []
        self._line_calls = []
        for i, (_pos, call_text, entity_id, _to, _canonical, program_label) in enumerate(self._calls):
            li = lines[i] if i < len(lines) else None
            badges = []
            if mode != LABEL_OFF:
                b = (beat_calc.fmt(li.beats)
                     if li and beat_calc.UNKNOWN not in li.beats.flags else "")
                tag = " · ".join(x for x in ((program_label if entity_id else ""), b) if x)
                if tag:
                    badges.append(f'<span style="{badge_style}">{tag}</span>')
                if li and li.tam is not None and (li.dynamic or li.warn):
                    sf = _t("seq_beats_sf").format(beats=f"{li.tam:g}")
                    if li.warn:
                        badges.append(f'<span style="font-size:{badge_size + 2}px;'
                                      f'color:{warn_col};">⚠</span>')
                    badges.append(f'<span style="{badge_style}font-style:italic;">'
                                  f'{sf}</span>')
            # Mapping-Stand, kein Programm/Beat: bleibt in jeder Anzeige hinter dem Call
            unmapped = ('&nbsp;<span style="font-size:10px;color:#ff6666;'
                        'font-style:italic;">?</span>') if entity_id is None else ""
            last = i == len(self._calls) - 1
            self._line_calls.append(i)
            if mode == LABEL_BELOW and badges:
                # Eigene Zeile in kleiner Schrift; der Umbruch steht IN der kleinen
                # Schrift, sonst bekaeme die Zeile die Hoehe der Call-Schrift.
                self._line_calls.append(i)
                badge = (f'{unmapped}<br><span style="font-size:{badge_size + 1}px;">'
                         + "&nbsp;".join(badges) + ("" if last else "<br>") + "</span>")
                sep = ""
            else:
                badge = "".join(f"&nbsp;{x}" for x in badges) + unmapped
                sep = "" if last else "<br>"
            if hl and call_text == hl:
                label = (f'<span style="background-color:#ffd54a;color:#212529;">'
                         f'{call_text}</span>')
            elif i == self._flow_line:
                label = (f'<span style="background-color:{line_bg};color:{line_fg};">'
                         f'{call_text}</span>')
            elif fail is not None and i == fail:
                label = f'<span style="color:#ff6666;">{call_text}</span>'
            else:
                label = call_text
            parts.append(f'<b>{label}</b>{badge}{sep}')
        text_color = self._text_color()
        return (f'<span style="font-size:{font_size}px;color:{text_color};">'
                + "".join(parts) + '</span>')

    def _recalc_font_size(self):
        """Passt Schriftgrösse so an, dass alle Calls die verfügbare Höhe füllen.

        Ueberlauf wird NIE toleriert: nach einer proportionalen Startschaetzung
        wird die Schrift sicher verkleinert, bis das gesamte Dokument in die
        verfuegbare Hoehe passt. Sonst schnitt die frueher genutzte 8-%-Toleranz
        bei grosser Schrift die letzte Zeile halb ab.
        """
        n = len(self._calls)
        if n == 0:
            return
        available = self._text_edit.height()
        self._text_edit.document().setDocumentMargin(2)
        if available < 20:
            self._text_edit.setHtml(self._make_html(14))
            return

        # Sicherheitsabstand, damit die Unterlaengen der letzten Zeile Platz haben.
        target = available - 6

        # 1) Startschaetzung aus der Zeilenzahl.
        font_size = max(10, min(72, int(available / (n * 1.2))))
        self._text_edit.setHtml(self._make_html(font_size))

        # 2) Eine proportionale Korrektur Richtung Ziel (fuellt auch Freiraum aus).
        doc_h = self._text_edit.document().size().height()
        if doc_h > 0:
            font_size = max(10, min(72, int(font_size * target / doc_h)))
            self._text_edit.setHtml(self._make_html(font_size))

        # 3) Sicher verkleinern, bis wirklich nichts mehr ueberlaeuft. Die
        #    Startschaetzung liegt meist schon nah dran, daher wenige Schritte.
        guard = 0
        while (font_size > 10 and guard < 12
               and self._text_edit.document().size().height() > target):
            font_size -= 1
            self._text_edit.setHtml(self._make_html(font_size))
            guard += 1

    def _update_header(self, seq_id: int):
        """BL-189: Fuellt die Header-Zeile mit Typ und Schwierigkeit der Sequenz.

        Leere Werte werden weggelassen; ist gar nichts gesetzt, bleibt die Zeile
        leer (nimmt dann kaum Platz weg)."""
        _calls, seq_type, difficulty = self._detail(seq_id)
        seq_type = (seq_type or "").strip()
        self._seq_type = seq_type
        difficulty = (difficulty or "").strip()
        parts = []
        if seq_type:
            parts.append(f"{_t('header_type')}: {seq_type}")
        if difficulty:
            parts.append(f"{_t('header_difficulty')}: {difficulty}")
        self._header_base = "   ·   ".join(parts)
        self._render_header()

    def _render_header(self):
        """Kopfzeile aus Typ/Schwierigkeit plus (intern#164) Summe der Beats nach
        CALLERLAB und bei Singern die Ampel; Warnknopf aus Square Flow (intern#247)."""
        parts = [p for p in (getattr(self, "_header_base", ""),) if p]
        b = self._beats
        light = None
        if b is not None and any(b.lines):
            parts.append(_t("seq_header_beats").format(beats=beat_calc.fmt(b.total)))
            light = b.light
        text = "   ·   ".join(parts)
        rich = html.escape(text)
        if light:
            text += "  ●"
            rich += (f'&nbsp;&nbsp;<span style="color:{self._skin_color(*_LIGHT_COLORS[light])};">'
                     '●</span>')
        self._lbl_header.setToolTip(_t("seq_header_beats_tooltip") if b and any(b.lines)
                                    else "")
        self._apply_flow_warn_button()
        self._header_text = text
        self._lbl_header.setText(rich)
        self._recalc_header_font()

    def _compute_beats(self):
        """intern#164: Beats je Zeile und Summe fuer die gezeigten Calls, mit den
        Square-Flow-Beats, falls vorhanden."""
        if not self._calls:
            self._beats = None
            return
        if self._beat_table is None:
            try:
                self._beat_table = beat_calc.BeatTable(self._db.get_call_timing_rows())
            except Exception as e:   # Anzeige ohne Beats statt Absturz
                print(f"[Sequences] Beat-Tabelle nicht lesbar: {e}")
                self._beat_table = beat_calc.BeatTable([])
        _t0 = perf_start()
        texts = tuple(c[1] for c in self._calls)
        if self._beat_figures[0] != texts:
            self._beat_figures = (texts, self._db.get_call_figures(texts))
        self._beats = beat_seq.sequence_info(
            self._beat_table, texts, self._beat_figures[1], self._seq_type,
            (self._flow or {}).get("beats"))
        perf_log(f"SeqView._compute_beats ({len(texts)} Zeilen)", _t0)

    # ---- Square Flow (intern#247) ----

    def set_flow_info(self, calls, info):
        """Ergebnis von Square Flow fuer die Sequenz mit diesen Calls. Gehoert es
        nicht (mehr) zur gezeigten Sequenz, wird es verworfen. info = None loescht.
        info: {"beats": [...], "total", "singer", "fail_card", "warn", "warn_text"}"""
        if info is not None and tuple(calls) != tuple(self.current_calls()):
            return
        if info == self._flow:
            return
        self._flow = info
        self._compute_beats()
        self._render_header()
        self._recalc_font_size()

    def set_flow_line(self, index):
        """Zeile, die Square Flow gerade tanzt, hinterlegen (-1 = keine)."""
        if index == self._flow_line:
            return
        self._flow_line = index
        if self._calls:
            self._text_edit.setHtml(self._make_html(self._html_font))

    def _apply_flow_warn_button(self):
        """Warn-Knopf vor "Taminations": nur mit Square Flow und bei einer Warnung."""
        flow = self._flow or {}
        show = bool(self._tam_allowed and flow.get("warn"))
        self._btn_flow_warn.setVisible(show)
        if show:
            warn = self._skin_mgr.color("warning", "#ef4444") if self._skin_mgr else "#ef4444"
            self._btn_flow_warn.setStyleSheet(f"color: {warn}; font-weight: bold;")

    def _show_flow_warning(self):
        text = (self._flow or {}).get("warn_text") or ""
        if text:
            QMessageBox.information(self, _t("seq_flow_warn_title"), text)

    def set_taminations_enabled(self, visible, online=True):
        """Knopf "In Taminations oeffnen": sichtbar mit Square Flow, aktiv nur online."""
        self._tam_allowed = bool(visible)
        self._tam_online = bool(online)
        self._apply_flow_warn_button()
        self._btn_tam.setVisible(visible)
        self._apply_tam_enabled(bool(self._seq_ids))
        self._btn_tam.setToolTip(_t("seq_tam_open_tooltip") if online
                                 else _t("seq_tam_offline_tooltip"))

    def request_edit(self):
        """Sequenz-Editor fuer die gezeigte Sequenz oeffnen (wie der Knopf)."""
        self._on_edit()

    def _recalc_header_font(self):
        """BL-189: Passt die Schriftgroesse der Header-Zeile so an, dass der Text
        die verfuegbare Breite des Widgets gut ausfuellt und damit gut lesbar ist.

        Sucht per QFontMetrics die groesste Schrift (in Grenzen), bei der der Text
        noch in die Breite passt, und wendet sie ueber das StyleSheet an. Wichtig:
        das Widget hat ein StyleSheet (Farbe), daher wird `setFont()` von Qt
        ignoriert — die Groesse MUSS per `font-size` im StyleSheet gesetzt werden.
        Leerer Header → nichts zu tun."""
        if not self._header_text:
            self._lbl_header.setStyleSheet(self._header_style())
            return
        avail = self._lbl_header.width() - 8  # kleiner Sicherheitsrand
        if avail < 20:
            return
        font = QFont(self._lbl_header.font())
        best = 11
        # 11..40 px sind ein sinnvoller Rahmen fuer eine einzeilige Info-Zeile.
        for size in range(11, 41):
            font.setPixelSize(size)
            if QFontMetrics(font).horizontalAdvance(self._header_text) <= avail:
                best = size
            else:
                break
        self._lbl_header.setStyleSheet(self._header_style(best))

    def _update_content(self):
        if not self._seq_ids:
            self._clear_content()
            return
        # Mit gezeigter Sequenz sind die Knoepfe frei, auf jedem Weg aus dem leeren
        # Detail (z. B. sync_pool + Zufallssprung per Regel, intern#289)
        self._set_actions_enabled(True)
        seq_id = self._seq_ids[self._current_idx]
        # intern#247: Square-Flow-Ergebnis gehoert zur vorigen Sequenz
        self._flow, self._flow_line = None, -1
        self._update_header(seq_id)
        self._update_nav()
        # intern#176: 6. Spalte (Teaching-Orders je Figur) wird hier durch das
        # fertige Programm-Etikett (Text) ersetzt; _make_html liest nur dieses.
        if self._labels is None:        # intern#263: mit dem Speicher gelesen
            self._labels = program_selection.label_by_band(
                self._db.get_all_dance_programs())
        self._calls = [
            c[:5] + (program_selection.call_program_label(
                c[5] or [], self._program_bands, self._labels),)
            for c in self._detail(seq_id)[0]]
        self._compute_beats()
        self._render_header()
        self._recalc_font_size()
        # Nochmal nach erstem Layout-Pass, damit height()/width() korrekt ist
        QTimer.singleShot(0, self._recalc_font_size)
        QTimer.singleShot(0, self._recalc_header_font)

    def _update_nav(self):
        """Positionsanzeige "x / y" und Zurueck/Weiter zum aktuellen Index."""
        self._lbl_pos.setText(f"{self._current_idx + 1} / {len(self._seq_ids)}")
        self._btn_prev.setEnabled(self._current_idx > 0)
        # BL-182: Im Würfel-Modus bleibt „Weiter" immer aktiv (solange mehr als
        # eine Sequenz vorhanden ist) — auch am nominellen Listenende, weil dann
        # zufällig gesprungen wird.
        if self._random_mode:
            self._btn_next.setEnabled(len(self._seq_ids) > 1)
        else:
            self._btn_next.setEnabled(self._current_idx < len(self._seq_ids) - 1)

    def shown_state(self):
        """Merker fuer restore_shown: (Sequenzliste, Index) der gezeigten
        Sequenz, None ohne Sequenz."""
        if not self._seq_ids or self._current_idx >= len(self._seq_ids):
            return None
        return list(self._seq_ids), self._current_idx

    def restore_shown(self, state):
        """intern#177: Nach einer Aenderung am Call-Mapping wieder dieselbe
        Sequenz zeigen und neu aus der DB lesen. Das Neuladen der Sequenzliste
        kann das Detail inzwischen auf eine andere Sequenz gestellt haben; ist
        die gemerkte Sequenz nicht mehr in der Liste (etwa jetzt ausgeblendet),
        gilt die gemerkte Liste weiter."""
        if state is None:
            return
        ids, idx = state
        seq_id = ids[idx]
        if seq_id in self._seq_ids:
            self._current_idx = self._seq_ids.index(seq_id)
        else:
            self._seq_ids, self._current_idx = ids, idx
        self._reload_details()
        self._set_actions_enabled(True)   # war das Detail inzwischen leer (intern#275)
        self._update_content()
        self._notify_current_sequence_changed()

    # ---- Rechtsklick: Call-Mapping fuer einen Call-Text (intern#177) ----

    def _call_index_at(self, pos):
        """Index in _calls der Zeile unter pos (Viewport-Koordinaten des
        Textfelds) oder None. _make_html trennt die Calls mit <br>: die Zahl der
        Zeilenumbrueche vor der Cursor-Position ist der Index in _calls."""
        if not self._calls:
            return None
        cursor = self._text_edit.cursorForPosition(pos)
        rect = self._text_edit.cursorRect(cursor)
        if not rect.top() <= pos.y() <= rect.bottom():
            return None     # unterhalb der letzten Zeile
        line = self._text_edit.toPlainText()[:cursor.position()].count("\n")
        # intern#164: Mit Etiketten unter dem Call hat ein Call zwei Textzeilen
        line_calls = self._line_calls or range(len(self._calls))
        return line_calls[line] if line < len(line_calls) else None

    def _call_text_at(self, pos):
        """Call-Text der Zeile unter pos oder None (intern#177)."""
        idx = self._call_index_at(pos)
        return self._calls[idx][1] if idx is not None else None

    def current_sequence_id(self):
        """intern#247: ID der gezeigten Sequenz oder None."""
        if not self._seq_ids or self._current_idx >= len(self._seq_ids):
            return None
        return self._seq_ids[self._current_idx]

    def current_sequence_type(self) -> str:
        """intern#247: Typ der gezeigten Sequenz (sequences.type), "" ohne."""
        return self._seq_type if self._seq_ids else ""

    def eventFilter(self, obj, event):
        """intern#247: Linksklick (ohne Textauswahl) auf eine Zeile meldet ihren
        Index an on_call_clicked. Das Ereignis laeuft weiter an Qt."""
        if (self.on_call_clicked is not None
                and obj is self._text_edit.viewport()
                and event.type() == QEvent.MouseButtonRelease
                and event.button() == Qt.LeftButton
                and not self._text_edit.textCursor().hasSelection()):
            idx = self._call_index_at(event.position().toPoint())
            if idx is not None:
                try:
                    self.on_call_clicked(idx)
                except Exception:
                    pass
        return super().eventFilter(obj, event)

    def _build_text_menu(self, pos):
        """Kontextmenue des Textfelds: der Eintrag zum Call-Mapping, darunter
        die Standard-Eintraege (Kopieren, Alles auswaehlen)."""
        menu = self._text_edit.createStandardContextMenu()
        first = menu.actions()[0] if menu.actions() else None
        call_text = self._call_text_at(pos) if self.on_open_call_mapping else None
        if call_text:
            act = QAction(_t("ctx_open_call_mapping_for_call_text"), menu)
            act.triggered.connect(
                lambda: self._open_call_mapping_for_call_text(call_text))
            menu.insertAction(first, act)
            menu.insertSeparator(first)
        # intern#164: Programm und Beats aus / hinter / unter dem Call
        group = QActionGroup(menu)
        for mode, key in ((LABEL_OFF, "seq_labels_off"), (LABEL_INLINE, "seq_labels_inline"),
                          (LABEL_BELOW, "seq_labels_below")):
            act = QAction(_t(key), menu)
            act.setCheckable(True)
            act.setChecked(mode == self._label_mode)
            act.setData(mode)
            group.addAction(act)
            act.triggered.connect(lambda _on=False, m=mode: self.set_label_mode(m))
            menu.insertAction(first, act)
        menu.insertSeparator(first)
        return menu

    def set_label_mode(self, mode):
        """intern#164: Etiketten aus / hinter / unter dem Call; in der INI gemerkt."""
        if mode not in LABEL_MODES:
            return
        self._label_mode = mode
        if self._settings is not None:
            self._settings.setValue(ini_keys.SEQ_DETAIL_LABELS, mode)
        if self._calls:
            self._recalc_font_size()

    def _on_text_context_menu(self, pos):
        menu = self._build_text_menu(pos)
        menu.exec(self._text_edit.viewport().mapToGlobal(pos))
        menu.deleteLater()

    def _open_call_mapping_for_call_text(self, call_text):
        """Call-Mapping oeffnen, gefiltert auf diesen Call-Text. Das Neuladen
        danach macht der Aufgerufene (P29MainWindow._open_call_mapping)."""
        self.on_open_call_mapping([call_text])

    def _on_program_ids_changed(self, ids):
        self.set_program_bands(program_selection.bands_for(
            self._db.get_all_dance_programs(), ids))

    def set_program_bands(self, bands):
        """intern#176: Tanzprogramm-Wahl uebernehmen und das Programm-Etikett
        der gezeigten Sequenz neu rechnen."""
        if bands == self._program_bands:
            return
        self._program_bands = bands
        if self._seq_ids:
            self._update_content()

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self._recalc_header_font()
        self._recalc_font_size()

    def _on_prev(self):
        if self._current_idx > 0:
            self._current_idx -= 1
            self._update_content()
            self._notify_current_sequence_changed()

    def _on_next(self):
        # BL-182: Würfel-Modus → zufälliger Sprung statt index+1.
        if self._random_mode:
            self._go_random()
            return
        if self._current_idx < len(self._seq_ids) - 1:
            self._current_idx += 1
            self._update_content()
            self._notify_current_sequence_changed()

    def _on_random_toggled(self, checked: bool):
        """BL-182: Würfel-Modus an/aus. Beim Einschalten wird das Session-
        Gedächtnis zurückgesetzt und die aktuell gezeigte Sequenz als bereits
        gesehen vorgemerkt, damit sie nicht sofort erneut gezogen wird."""
        self._random_mode = checked
        if checked:
            self._seen_ids = set()
            if self._seq_ids and 0 <= self._current_idx < len(self._seq_ids):
                self._seen_ids.add(self._seq_ids[self._current_idx])
        # Next-Button-Zustand an den neuen Modus anpassen.
        if self._seq_ids:
            self._update_content()

    def _go_random(self):
        """BL-182: Springt zu einer zufälligen anderen Sequenz aus der aktuell
        gefilterten Liste. Ziehen ohne Zurücklegen: in dieser Session bereits
        gezeigte Sequenzen werden übersprungen. Ist der Pool erschöpft, wird er
        STILL erneuert (keine Meldung) — wichtig für den Live-Betrieb und für
        Dynamic Lyrics im Singing Call, wo ein Dialog stören würde."""
        n = len(self._seq_ids)
        if n == 0:
            return
        if n == 1:
            # Nur eine Sequenz: nichts zu würfeln, aber Spiegelung anstoßen.
            self._current_idx = 0
            self._seen_ids = {self._seq_ids[0]}
            self._update_content()
            self._notify_current_sequence_changed()
            return
        pool = [i for i in range(n)
                if self._seq_ids[i] not in self._seen_ids and i != self._current_idx]
        if not pool:
            # Pool erschöpft → still erneuern; aktuelle Sequenz weiter ausschließen.
            self._seen_ids = set()
            pool = [i for i in range(n) if i != self._current_idx]
        self._current_idx = random.choice(pool)
        self._seen_ids.add(self._seq_ids[self._current_idx])
        self._update_content()
        self._notify_current_sequence_changed()

    def random_start(self):
        """BL-182: Waehlt eine zufaellige START-Sequenz, wenn der Zufallsmodus an ist
        — fuer den Dynamic-Lyrics-Start, damit auch die ERSTE Sequenz gemischt ist
        (statt immer der deterministischen Nr. 1). Respektiert und FUEHRT das
        Session-Gedaechtnis (_seen_ids) fort: gezogen wird aus den noch nicht
        gesehenen Sequenzen; ist der Pool erschoepft, wird er still erneuert.
        No-Op, wenn Zufall aus ist oder die Liste leer ist."""
        n = len(self._seq_ids)
        if not self._random_mode or n == 0:
            return
        pool = [i for i in range(n) if self._seq_ids[i] not in self._seen_ids]
        if not pool:
            # Alles in dieser Session schon gehabt -> still erneuern.
            self._seen_ids = set()
            pool = list(range(n))
        self._current_idx = random.choice(pool)
        self._seen_ids.add(self._seq_ids[self._current_idx])
        self._update_content()
        self._notify_current_sequence_changed()

    def sync_pool(self, seq_ids: list):
        """BL-182: Aktualisiert die gefilterte Sequenzliste (den Zufalls-Pool)
        auf den uebergebenen Stand, OHNE die Anzeige zu resetten und OHNE das
        Session-Gedaechtnis (_seen_ids) zu verwerfen.

        Wird vor dem per-Regel ausgeloesten Zufallssprung gerufen, damit dieser
        sich garantiert an die aktuell eingestellten Filter haelt — auch wenn
        der Live-Sync (on_filter_changed_detail) bei verstecktem Dock nicht
        gegriffen hat. Ids, die nicht mehr im Filter sind, fallen aus _seen_ids
        heraus; die gerade gezeigte Sequenz behaelt (falls noch enthalten) ihren
        Index, damit sie beim naechsten Zug korrekt ausgeschlossen bleibt."""
        if seq_ids == self._seq_ids:
            return
        cur_id = (self._seq_ids[self._current_idx]
                  if 0 <= self._current_idx < len(self._seq_ids) else None)
        self._seq_ids = seq_ids
        self._seen_ids = {sid for sid in self._seen_ids if sid in seq_ids}
        if cur_id in seq_ids:
            self._current_idx = seq_ids.index(cur_id)
        else:
            self._current_idx = 0

    def _on_to_notes(self):
        if self._seq_ids and self.on_add_to_notes:
            self.on_add_to_notes(self._seq_ids[self._current_idx])

    def _on_edit(self):
        if self._seq_ids and self.on_edit_sequence:
            self.on_edit_sequence(self._seq_ids[self._current_idx])

    def _on_delete(self):
        """Loescht die aktuelle Sequenz nach Rueckfrage."""
        if not self._seq_ids or not self.on_delete_sequence:
            return
        seq_id = self._seq_ids[self._current_idx]
        reply = QMessageBox.question(
            self, _t("delete_sequence_title"),
            _t("confirm_delete_sequence_one"),
            QMessageBox.Yes | QMessageBox.No, QMessageBox.No
        )
        if reply != QMessageBox.Yes:
            return
        self.on_delete_sequence(seq_id)

    def remove_id_after_delete(self, seq_id: int):
        """Eine geloeschte Sequenz austragen, siehe remove_ids_after_delete."""
        self.remove_ids_after_delete([seq_id])

    def remove_ids_after_delete(self, seq_ids, list_ids=None):
        """Wird vom Hauptfenster aufgerufen, nachdem Sequenzen geloescht wurden.

        War die gezeigte dabei, springt das Detail zur naechsten verbliebenen
        (am Ende zur vorigen) und meldet den Wechsel einmal. Sonst bleibt die
        gezeigte Sequenz stehen, nur Index und Positionsanzeige ruecken nach;
        kein Wechsel, also keine Meldung (intern#281).

        list_ids: die Sequenzliste nach dem Loeschen, als Liste oder als
        Callable, das sie liefert. Bleibt vom Detail nichts uebrig, die Liste
        hat aber Treffer (z. B. letzte Sequenz eines Typs geloescht, der
        Typfilter faellt auf "Alle" zurueck), zeigt das Detail die Liste ab der
        ersten Sequenz (Entscheidung David, Review zu #213). Das Callable wird
        nur in diesem Leer-Fall gerufen: Die Abfrage kostet auf grossen DBs
        rund 20 ms im Hauptthread (Review zu #215).
        """
        deleted = set(seq_ids) & set(self._seq_ids)
        if not deleted:
            return
        shown = self.current_sequence_id()
        # Verbliebene vor der gezeigten Position = Index der naechsten verbliebenen
        kept_before = sum(1 for sid in self._seq_ids[:self._current_idx]
                          if sid not in deleted)
        self._seq_ids = [sid for sid in self._seq_ids if sid not in deleted]
        if not self._seq_ids:
            if callable(list_ids):
                list_ids = list_ids()
            fallback = [sid for sid in (list_ids or ()) if sid not in deleted]
            if fallback:
                self.set_sequence(self._db, fallback, 0)   # meldet den Wechsel einmal
                return
            self._current_idx = 0
            self._show_empty()
            return
        if shown is not None and shown not in deleted:
            self._current_idx = self._seq_ids.index(shown)
            self._update_nav()
            return
        self._current_idx = min(kept_before, len(self._seq_ids) - 1)
        self._update_content()
        # intern#275: Square Flow und Lyric-Feld folgen der neu gezeigten Sequenz
        self._notify_current_sequence_changed()

    def _clear_content(self):
        """Leere Liste (Filter ohne Treffer oder letzte Sequenz geloescht).
        Auch die Calls leeren: current_calls() meldet sonst noch die vorige
        Sequenz, und Square Flow rechnet sie ohne ID neu (intern#270)."""
        self._calls = []
        self._flow, self._flow_line = None, -1
        self._beats = None
        self._text_edit.clear()
        # Ueber _render_header leeren: raeumt Text, Tooltip und Square-Flow-
        # Warnknopf auf einmal auf (sonst bleiben alte Beats/Warnung stehen).
        self._header_base = ""
        self._seq_type = ""
        self._render_header()
        self._lbl_pos.setText("0 / 0")
        self._btn_prev.setEnabled(False)
        self._btn_next.setEnabled(False)
        self._set_actions_enabled(False)

    def _set_actions_enabled(self, enabled: bool):
        """Loeschen, Bearbeiten und +Notiz gemeinsam schalten, dazu "Taminations"
        (nur mit Square Flow und online, intern#275)."""
        for btn in (self._btn_delete, self._btn_edit, self._btn_to_notes):
            btn.setEnabled(enabled)
        self._apply_tam_enabled(enabled)

    def _apply_tam_enabled(self, has_sequence: bool):
        """"Taminations" nur mit Sequenz, mit Square Flow und online (intern#275)."""
        self._btn_tam.setEnabled(has_sequence and self._tam_allowed and self._tam_online)

    def _show_empty(self):
        """Leert die Anzeige nach Loeschen der letzten Sequenz."""
        self._clear_content()
        self._notify_sequences_changed()
        # intern#275: Square Flow bekommt [] und zeigt "keine Sequenz"
        self._notify_current_sequence_changed()

    def keyPressEvent(self, event):
        if event.key() == Qt.Key_Left:
            self._on_prev()
        elif event.key() == Qt.Key_Right:
            self._on_next()
        else:
            super().keyPressEvent(event)


class SequencesWidget(QWidget):
    """Sequenzen-Fenster: Anzeige und Filterung von Singing-Call-Sequenzen.

    Features:
      - Contains-Filter (Autocomplete: welcher Call ist enthalten)
      - Limit-Filter (Programm-Level: nur Sequenzen bis zu diesem Level)
      - Lazy Loading (50er-Bloecke)
      - Zoom [-/+] mit Prozentanzeige (wie LyricsWidget)
      - Remapping-Button (Zahnrad)
      - Klick auf Zeile: SequenceViewWidget im Dock aktualisieren
    """

    _PAGE_SIZE = 50   # Lazy Loading: Bloecke a 50 Zeilen
    _ALL_ROWS = float("inf")   # _load_sequences(until=...): alle Zeilen
    _ROLE_UNMAPPED = Qt.UserRole + 1   # Spalte 0: Sequenz hat Call-Texte ohne Zuordnung
    _ZOOM_MIN = 50    # Prozent; SETTINGS_META["sequences/zoom_pct"] muss passen
    _ZOOM_MAX = 200
    _ZOOM_STEP = 25   # intern#186: wie die Stufen der Zoom-Auswahl

    def __init__(self, db, skin_mgr=None, settings=None, session=None):
        super().__init__()
        self.db = db
        self._skin_mgr = skin_mgr
        self._settings = settings  # QSettings fuer Voreinstellungen (optional)
        self._zoom_pct = 100       # Zoom-Prozent
        self._total_count = 0      # Gesamtanzahl (gefiltert)
        self._loaded_count = 0     # Bisher geladene Zeilen
        self._program_bands = None # MS50: Band-Menge der aktuellen Lokation (Mengen-Filter)
        self.on_open_detail = None           # callback(seq_ids, current_idx) → setzt SequenceViewWidget
        self.on_filter_changed_detail = None  # callback() → Filter geaendert, Dock zuruecksetzen
        self.on_add_to_notes = None           # callback(seq_id)
        self.on_add_filter_to_notes = None    # callback() → aktive Filter als Shortcode
        self.on_sequences_deleted = None      # callback(seq_ids) → SequenceView informieren
        self.on_open_call_mapping = None      # callback(call_texts) → Call-Mapping mit Fokus
        self.on_remap = None                  # intern#277: Remapping (Zahnrad) ueber main
        self.on_new_sequence = None           # intern#215: callback() → Editor leer
        self.on_edit_sequence = None          # intern#215: callback(seq_id) → Editor
        self._loading = False      # Schutz gegen Endlos-Nachladen
        # intern#119: "Auch ausgeblendete Sequenzen anzeigen" zeigt die Sequenzen ohne
        # Einstufung (rot, intern#156 sonst immer aus) und setzt die Tanzprogramm-Wahl
        # NUR fuer diese Liste aus (Session/Player bleiben unberuehrt). Der naechste
        # Filter- oder Programmwechsel oder "Nicht zugeordnete Sequenzen ausblenden"
        # hebt das wieder auf.
        self._show_hidden = False
        # intern#258: Stufe "immer anzeigen". Rote Sequenzen bleiben in der Liste,
        # die Tanzprogramm-Wahl filtert weiter; Filter- und Programmwechsel
        # aendern nichts. _include_toggles: Stufe 3 ist eingestellt, der Rechtsklick
        # schaltet dann _include_hidden bis zum naechsten Start hin und her.
        self._include_hidden = False
        self._include_toggles = False
        # intern#258: Waehrend holding_hidden() beendet ein Wechsel das Aussetzen nicht.
        self._hold_hidden = False
        # Per Rechtsklick eingeblendet: bleibt ueber Filterwechsel (intern#186)
        self._keep_hidden = False
        # BL-190: Teaching-Order-Grenze des aktuell gewaehlten Tanzprogramms.
        # Steuert nur die Sortierung der Contains-Vorschlaege (Programm-Calls
        # zuerst), kein harter Filter. None = keine Programm-Sortierung.
        self._program_sort_to = None

        self._build_ui()
        # intern#142: Tanzprogramm-Wahl aus der aktuellen Sitzung. Beim Start nur
        # die Baender setzen (defer_load): das teure Laden macht _init_sequences()
        # nach window.show().
        if session is not None:
            self._session = session
            self.set_program_bands(program_selection.bands_for(
                db.get_all_dance_programs(), session.program_ids), defer_load=True)
            session.program_ids_changed.connect(self._on_program_ids_changed)

    # intern#186: Unter dieser Breite legt sich die ausgeklappte Filterspalte
    # ueber die Liste statt daneben (11-Zoll-Convertible, Dock schmal).
    _PANEL_WIDTH = 270
    _OVERLAY_BELOW = 560
    # intern#300: Listenspalten, Index = logische Spalte: (Name, Textschluessel,
    # Sortierung aus SequencesMixin._SEQ_SORT oder None). "Sequenz" bleibt immer
    # sichtbar; Reihenfolge per Ziehen, alles in sequences/header_state.
    # Programm sortiert wie Hoechste Figur: nach deren Teaching-Order.
    # Startbreite in Pixeln (Sequenz nimmt den Rest).
    _COLUMNS = (
        ("sequence", "header_sequence", "id", 0),
        ("program", "header_program", "figure", 90),
        # Typ-Namen sind lang ("Singer (Corner progression)")
        ("type", "header_type", "type", 140),
        ("difficulty", "header_difficulty", "difficulty", 80),
        ("figure", "header_highest_figure", "figure", 160),
        ("calls", "header_call_count", "calls", 60),
        ("tags", "header_tags", "tags", 120),
        # Beats je Zeile in Python gerechnet: nicht sortierbar (intern#300)
        ("beats", "header_beats", None, 80),
    )
    _COL = {c[0]: i for i, c in enumerate(_COLUMNS)}
    _HIDDEN_AT_START = {"program", "figure", "calls", "tags", "beats"}
    _ROLE_CALLS = Qt.UserRole + 2      # Spalte 0: Call-Texte (fuer die Beats)
    _BEATS_CHUNK = 10                  # Zeilen je Schritt: ~2 ms, Audio-Regel

    def _flat_icon(self, name: str) -> QIcon:
        """Icon fuer einen flachen Knopf (autoRaise, ohne Button-Flaeche).

        Der Icon-Cache liegt in icon_color vor, gedacht fuer button_bg; auf dem
        Hintergrund der Filterspalte waere das in Win11/Light weiss auf hell und
        in Elegant dunkel auf dunkel (intern#312). Darum in Textfarbe.
        Leeres QIcon ohne Skin."""
        if not self._skin_mgr:
            return QIcon()
        return tinted_icon(self._skin_mgr, name, "text")

    def _build_ui(self):
        layout = QVBoxLayout(self)
        layout.setContentsMargins(6, 6, 6, 6)
        layout.setSpacing(4)

        skin_dir = ""
        if self._skin_mgr and self._skin_mgr.icon_dir:
            skin_dir = self._skin_mgr.icon_dir.replace("\\", "/")

        # --- Filterzustand (intern#186) ---
        # Enthaelt: gewaehlte Figuren in Wahl-Reihenfolge {entity_id: name}
        self._contains = {}
        self._sort = ("id", False)      # Kopfzeile: (Spalte, absteigend)
        self._sort_col = 0
        self._known_types = []
        self._difficulty_order = []
        self._tag_order = []

        # --- Filterspalte links (Variante A) ---
        self._filter_panel = QFrame()
        self._filter_panel.setObjectName("seqFilterPanel")
        self._filter_panel.setFrameShape(QFrame.StyledPanel)
        self._filter_panel.setFixedWidth(self._PANEL_WIDTH)
        self._filter_panel.setAutoFillBackground(True)   # deckt im Overlay die Liste ab
        outer = QVBoxLayout(self._filter_panel)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)
        # Kopf: "Filter (n)" + Einklappen (Design-Durchgang: oben statt unten)
        top = QHBoxLayout()
        top.setContentsMargins(8, 4, 2, 2)
        self._label_filter_title = QLabel(_t("seq_filter_panel"))
        self._label_filter_title.setStyleSheet("font-weight: bold;")
        top.addWidget(self._label_filter_title)
        top.addStretch()
        self._link_color = (self._skin_mgr.color("focus_border", "#8f8cc9")
                            if self._skin_mgr else "#8f8cc9")
        self._reset_all = QLabel(
            f'<a href="#" style="color: {self._link_color};">{_t("seq_filter_reset_all")}</a>')
        self._reset_all.setToolTip(_t("seq_filter_reset_all_tooltip"))
        self._reset_all.linkActivated.connect(lambda _href: self.reset_filters())
        self._reset_all.setVisible(False)
        top.addWidget(self._reset_all)
        self._btn_panel_collapse = QToolButton()
        self._btn_panel_collapse.setAutoRaise(True)
        self._btn_panel_collapse.setToolTip(_t("seq_filter_collapse_tooltip"))
        flat = self._flat_icon("arrow-w.svg")
        if not flat.isNull():
            self._btn_panel_collapse.setIcon(flat)
        else:
            self._btn_panel_collapse.setText("\u00ab")
        self._btn_panel_collapse.clicked.connect(lambda: self.set_filter_panel_open(False))
        top.addWidget(self._btn_panel_collapse)
        outer.addLayout(top)
        # Inhalt scrollt als Ganzes: Listen zeigen alle Zeilen, nichts wird
        # gequetscht oder ueberlappt (niedriges Dock).
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.NoFrame)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        inner = QWidget()
        panel = QVBoxLayout(inner)
        panel.setContentsMargins(6, 0, 6, 6)
        panel.setSpacing(4)
        scroll.setWidget(inner)
        outer.addWidget(scroll, 1)
        self._value_resets = []        # (Werte-Liste, "zuruecksetzen"-Link)

        # Limit + Nur
        panel.addWidget(QLabel(_t("label_limit")))
        self._combo_limit = QComboBox()
        self._combo_limit.setToolTip(_t("tooltip_limit"))
        # BL-190: Limit als Suchfeld mit Substring-Vorschlaegen.
        self._combo_limit.setEditable(True)
        self._combo_limit.setInsertPolicy(QComboBox.NoInsert)
        self._combo_limit.currentIndexChanged.connect(self._on_limit_changed)
        install_combo_click_to_open(self._combo_limit)
        self._setup_search_combo(self._combo_limit)
        self._fit_combo_to_panel(self._combo_limit)
        panel.addWidget(self._combo_limit)

        # "Nur"-Checkbox: hoechster Call muss im Programm des Limits liegen
        self._check_only_program = QCheckBox(_t("check_only_program"))
        self._check_only_program.setToolTip(_t("tooltip_only_program"))
        # langer Text (Review #224): kuerzen statt die Spalte zu verbreitern
        self._check_only_program.setMinimumWidth(1)
        # Voreinstellung aus der INI (sequences/only_program_default) — vor dem
        # connect(), damit der Aufbau kein _on_filter_changed ausloest.
        if self._settings is not None:
            self._check_only_program.setChecked(
                str(self._settings.value(
                    "sequences/only_program_default", "false")).lower() == "true")
        self._check_only_program.toggled.connect(self._on_filter_changed)
        panel.addWidget(self._check_only_program)

        # Enthaelt: Suchfeld fuegt Figuren hinzu, darunter die gewaehlten (je
        # mit x zum Entfernen), ab zwei Figuren "eine davon / alle".
        panel.addSpacing(6)
        panel.addWidget(QLabel(_t("label_contains")))
        self._combo_contains = QComboBox()
        self._combo_contains.setEditable(True)
        self._combo_contains.setInsertPolicy(QComboBox.NoInsert)
        self._combo_contains.setToolTip(_t("tooltip_contains"))
        self._combo_contains.currentIndexChanged.connect(self._on_contains_picked)
        # intern#186: Klick ins Feld = tippen (Vorschlaege mit dem Getippten
        # irgendwo im Namen), die Liste oeffnet nur der Pfeil. Frueher oeffnete
        # jeder Klick die Liste, und man musste erst den leeren Eintrag waehlen.
        # BL-190: Substring-Suche (nicht nur Wortanfang) + Clear-Button (x).
        self._setup_search_combo(self._combo_contains)
        self._fit_combo_to_panel(self._combo_contains)
        self._combo_contains.lineEdit().setPlaceholderText(_t("seq_contains_add_placeholder"))
        panel.addWidget(self._combo_contains)
        self._chip_bg = (self._skin_mgr.color("muted_bg", "#424242")
                         if self._skin_mgr else "#424242")
        self._contains_rows = QVBoxLayout()
        self._contains_rows.setSpacing(3)
        panel.addLayout(self._contains_rows)
        self._contains_mode = QWidget()
        self._contains_mode.setToolTip(_t("seq_contains_mode_tooltip"))
        mode = QVBoxLayout(self._contains_mode)
        mode.setContentsMargins(0, 2, 0, 0)
        mode.setSpacing(0)
        mode.addWidget(QLabel(_t("seq_contains_mode_label")))
        radios = QHBoxLayout()
        radios.setSpacing(14)
        self._radio_any = QRadioButton(_t("seq_contains_or"))
        self._radio_all = QRadioButton(_t("seq_contains_and"))
        self._radio_any.setChecked(True)
        group = QButtonGroup(self._contains_mode)
        for r in (self._radio_any, self._radio_all):
            group.addButton(r)
            radios.addWidget(r)
        radios.addStretch()
        mode.addLayout(radios)
        self._radio_all.toggled.connect(self._on_contains_mode)
        panel.addWidget(self._contains_mode)

        # Schwierigkeit, Tags, Typ: Haken, je mit Anzahl
        self._list_difficulty = ValueList()
        self._add_value_section(panel, _t("label_difficulty"), self._list_difficulty)
        self._list_tags = ValueList()
        self._add_value_section(panel, _t("label_tags"), self._list_tags)
        # Ohne Tags in der Datenbank: Hinweis statt leerer Liste (der Filter
        # bleibt sichtbar, man sieht, dass es ihn gibt).
        self._tags_none = QLabel(_t("seq_tags_none"))
        self._tags_none.setEnabled(False)
        self._tags_none.setWordWrap(True)
        panel.addWidget(self._tags_none)

        # Freitext (Review #224): Teilwort im Wortlaut der Calls, auch in Zeilen
        # ohne Zuordnung. Neu geladen wird erst nach einer Tipppause.
        panel.addSpacing(6)
        panel.addWidget(QLabel(_t("label_text_search")))
        self._edit_text = QLineEdit()
        self._edit_text.setPlaceholderText(_t("seq_text_placeholder"))
        self._edit_text.setToolTip(_t("seq_text_tooltip"))
        self._edit_text.setClearButtonEnabled(True)
        self._text_timer = QTimer(self)
        self._text_timer.setSingleShot(True)
        self._text_timer.setInterval(300)
        self._text_timer.timeout.connect(self._on_filter_changed)
        self._edit_text.textChanged.connect(lambda _text: self._text_timer.start())
        panel.addWidget(self._edit_text)
        self._list_type = ValueList(single=True)
        self._add_value_section(panel, _t("label_type"), self._list_type)
        panel.addStretch(1)

        # --- Tabelle ---
        self._table = QTableWidget()
        self._table.setColumnCount(len(self._COLUMNS))
        self._table.setHorizontalHeaderLabels([_t(c[1]) for c in self._COLUMNS])
        self._table.setSelectionBehavior(QAbstractItemView.SelectRows)
        self._table.setSelectionMode(QAbstractItemView.ExtendedSelection)
        self._table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        header = self._table.horizontalHeader()
        header.setTextElideMode(Qt.ElideRight)   # sonst links und rechts abgeschnitten
        header.setSectionResizeMode(0, QHeaderView.Stretch)
        header.setSectionsMovable(True)       # intern#300: Reihenfolge per Ziehen
        self._beats_todo = []                  # intern#300: Zeilen ohne Beats
        self._beats_planned = False            # ein singleShot steht aus
        self._beat_table = None
        self._light_icons = {}
        if not self._restore_header():
            self._reset_columns(save=False)
        # intern#186: Klick auf die Kopfzeile sortiert (in der Abfrage, die Liste
        # laedt nach). Sequenz = Reihenfolge des Imports.
        header.setSectionsClickable(True)
        header.setSortIndicatorShown(True)
        header.setSortIndicator(0, Qt.AscendingOrder)
        header.sectionClicked.connect(self._on_header_clicked)
        header.sectionMoved.connect(lambda *_a: self._save_header())
        header.sectionResized.connect(lambda *_a: self._save_header())
        # Review #224 / intern#300: Rechtsklick auf die Kopfzeile = Spaltenliste
        header.setContextMenuPolicy(Qt.CustomContextMenu)
        header.customContextMenuRequested.connect(self._on_header_menu)
        # BL-166: STRG + Mausrad zoomt (intern#186: einziger Zoom-Weg)
        install_ctrl_wheel_zoom(self._table, self._on_zoom_in, self._on_zoom_out)
        zoom_reset = QShortcut(QKeySequence("Ctrl+0"), self._table)
        zoom_reset.setContext(Qt.WidgetWithChildrenShortcut)
        zoom_reset.activated.connect(lambda: self.set_zoom(100))
        self._table.verticalHeader().setVisible(False)
        self._table.verticalScrollBar().valueChanged.connect(self._on_scroll)
        self._table.cellClicked.connect(self._on_cell_clicked)
        self._table.setContextMenuPolicy(Qt.CustomContextMenu)
        self._table.customContextMenuRequested.connect(self._on_context_menu)

        # Die Filterspalte steckt nie im Layout, sonst zaehlte sie zur
        # Mindestbreite und ein schmales Dock koennte nie ueberlagern. Daneben =
        # linker Rand der Liste in Spaltenbreite (_place_filter_panel).
        self._filter_panel.setParent(self)
        # Eingeklappt bleibt eine schmale Leiste mit Trichter und Anzahl der
        # aktiven Filter: man sieht, dass gefiltert wird, und klappt hier auf.
        self._filter_rail = QFrame()
        self._filter_rail.setObjectName("seqFilterRail")
        self._filter_rail.setFrameShape(QFrame.StyledPanel)
        self._filter_rail.setFixedWidth(30)
        rail = QVBoxLayout(self._filter_rail)
        rail.setContentsMargins(1, 4, 1, 4)
        rail.setSpacing(2)
        self._btn_panel_expand = QToolButton()
        self._btn_panel_expand.setAutoRaise(True)
        self._btn_panel_expand.setToolTip(_t("seq_filter_expand_tooltip"))
        flat = self._flat_icon("filter.svg")
        if not flat.isNull():
            self._btn_panel_expand.setIcon(flat)
        else:
            self._btn_panel_expand.setText("\u22bd")
        self._btn_panel_expand.clicked.connect(lambda: self.set_filter_panel_open(True))
        rail.addWidget(self._btn_panel_expand, 0, Qt.AlignHCenter)
        self._rail_count = QLabel("")
        self._rail_count.setAlignment(Qt.AlignHCenter)
        rail.addWidget(self._rail_count)
        rail.addStretch()
        self._body = QHBoxLayout()
        self._body.setSpacing(4)
        self._body.addWidget(self._filter_rail)
        self._body.addWidget(self._table, 1)
        layout.addLayout(self._body, 1)

        # --- Leiste unten: Status, Aktionen (Variante B) ---
        # Zwei Gruppen, die bei schmalem Fenster untereinander rutschen
        # (_wrap_bar): Status/Zoom/Anzahl und die Knoepfe.
        self._bar = QBoxLayout(QBoxLayout.LeftToRight)
        self._bar.setSpacing(6)
        bar = self._bar_info = QHBoxLayout()
        bar.setSpacing(6)
        self._bar.addLayout(bar, 1)

        self._label_status = QLabel(_t("no_sequences_loaded"))
        # darf schrumpfen, sonst bestimmt der Statustext die Mindestbreite
        self._label_status.setMinimumWidth(1)
        dim = self._skin_mgr.color("text_dim", "#999999") if self._skin_mgr else "#999999"
        self._label_status.setStyleSheet(f"font-size: 11px; color: {dim};")
        bar.addWidget(self._label_status, 1)

        # Zoom: Auswahl in 25-%-Schritten, dazu Strg+Mausrad und Strg+0
        self._combo_zoom = QComboBox()
        self._combo_zoom.setToolTip(_t("seq_zoom_reset_tooltip"))
        for pct in range(self._ZOOM_MIN, self._ZOOM_MAX + 1, self._ZOOM_STEP):
            self._combo_zoom.addItem(f"{pct} %", pct)
        self._combo_zoom.setCurrentIndex(self._combo_zoom.findData(100))
        self._combo_zoom.currentIndexChanged.connect(
            lambda i: self.set_zoom(self._combo_zoom.itemData(i)))
        bar.addWidget(self._combo_zoom)

        # intern#186: Aktionen an einem Ort; +Notiz und Loeschen wirken auf die
        # markierten Sequenzen und sind nur mit Markierung aktiv.
        self._label_selected = QLabel("")
        self._label_selected.setStyleSheet(f"font-size: 11px; color: {dim};")
        bar.addWidget(self._label_selected)
        # intern#215: Die Knoepfe in zwei Gruppen, die bei schmalem Fenster
        # ihrerseits untereinander rutschen (_wrap_bar). Sonst haelt die
        # laengere Knopfzeile das Dock ueber _OVERLAY_BELOW.
        self._bar_actions = QBoxLayout(QBoxLayout.LeftToRight)
        self._bar_actions.setSpacing(6)
        self._bar.addLayout(self._bar_actions)
        bar = self._bar_notes = QHBoxLayout()
        bar.setSpacing(6)
        self._bar_actions.addLayout(bar)

        self._btn_seq_to_notes = QPushButton(_t("btn_to_notes"))
        self._btn_seq_to_notes.setToolTip(_t("btn_to_notes_tooltip_seq"))
        self._btn_seq_to_notes.clicked.connect(self._on_seq_to_notes)
        bar.addWidget(self._btn_seq_to_notes)

        self._btn_filter_to_notes = QPushButton(_t("btn_filter_to_notes"))
        self._btn_filter_to_notes.setToolTip(_t("btn_filter_to_notes_tooltip"))
        self._btn_filter_to_notes.clicked.connect(self._on_filter_to_notes)
        bar.addWidget(self._btn_filter_to_notes)

        bar = self._bar_edit = QHBoxLayout()
        bar.setSpacing(6)
        self._bar_actions.addLayout(bar)

        # intern#215: Anlegen und Bearbeiten auch von hier, nicht nur ueber das
        # Menue bzw. das Sequenz-Detail (Support-Fall: Weg nicht gefunden).
        self._btn_new_seq = QPushButton(_t("btn_new_sequence"))
        self._btn_new_seq.setToolTip(_t("btn_new_sequence_tooltip"))
        self._btn_new_seq.clicked.connect(self._on_new_sequence)
        bar.addWidget(self._btn_new_seq)

        self._btn_edit_seq = QPushButton(_t("btn_edit_sequence"))
        self._btn_edit_seq.setToolTip(_t("btn_edit_sequence_tooltip"))
        self._btn_edit_seq.clicked.connect(self._on_edit_selected)
        bar.addWidget(self._btn_edit_seq)
        # Kurzer Text plus Icon (Wunsch David): die Leiste bleibt schmal genug
        # fuers Ueberlagern, der volle Text steht im Tooltip und im Rechtsklick.
        if skin_dir:
            self._btn_new_seq.setIcon(QIcon(f"{skin_dir}/plus.svg"))
            self._btn_edit_seq.setIcon(QIcon(f"{skin_dir}/pencil.svg"))

        self._btn_delete_seq = QPushButton(_t("btn_delete_sequence"))
        self._btn_delete_seq.setToolTip(_t("btn_delete_sequence_tooltip"))
        self._btn_delete_seq.clicked.connect(self._on_delete_selected)
        bar.addWidget(self._btn_delete_seq)

        self._btn_gear = QPushButton()
        self._btn_gear.setFixedSize(28, 28)
        self._btn_gear.setToolTip(_t("tooltip_remapping"))
        if skin_dir:
            self._btn_gear.setIcon(QIcon(f"{skin_dir}/gear.svg"))
        else:
            self._btn_gear.setText("\u2699")
        self._btn_gear.clicked.connect(self._on_remapping)
        bar.addWidget(self._btn_gear)
        layout.addLayout(self._bar)

        # Button-Status an Selektion koppeln
        self._table.itemSelectionChanged.connect(self._update_selection_actions)
        self._update_selection_actions()

        # Filterspalte: Zustand aus der INI (intern#186, Live-Nutzung neben den
        # Lyrics: einmal zuklappen, bleibt zu). intern#299: Ein fester
        # Startzustand geht dem gemerkten vor.
        self._panel_open = True
        if self._settings is not None:
            start = ini_keys.get(self._settings, ini_keys.SEQ_FILTER_PANEL_START)
            if start in ("open", "closed"):
                self._panel_open = start == "open"
            else:
                self._panel_open = bool(ini_keys.get(
                    self._settings, ini_keys.SEQ_FILTER_PANEL_OPEN, type=bool))
        self._place_filter_panel()

        # Default-Eintraege fuer Dropdowns
        self._show_contains()
        self._populate_dropdowns()

    @staticmethod
    def _fit_combo_to_panel(combo):
        """Sonst meldet die Combo ihren laengsten Eintrag als Mindestbreite, und
        der Inhalt der Filterspalte laeuft rechts aus dem Bild."""
        combo.setSizeAdjustPolicy(QComboBox.AdjustToMinimumContentsLengthWithIcon)
        combo.setMinimumContentsLength(8)

    def _add_value_section(self, panel, title, value_list):
        """intern#186: Ueberschrift mit "zuruecksetzen" (nur bei Wahl sichtbar)
        und Werte-Liste in voller Hoehe (die Spalte scrollt als Ganzes)."""
        header = QWidget()
        row = QHBoxLayout(header)
        row.setContentsMargins(0, 6, 0, 0)
        row.addWidget(QLabel(title))
        row.addStretch()
        reset = QLabel(
            f'<a href="#" style="color: {self._link_color};">{_t("seq_filter_reset")}</a>')
        reset.setToolTip(_t("seq_filter_clear_tooltip"))
        reset.linkActivated.connect(lambda _href: self._clear_value_list(value_list))
        reset.setVisible(False)
        row.addWidget(reset)
        self._value_resets.append((value_list, reset))
        panel.addWidget(header)
        value_list.fit_rows = 1000
        value_list.setVerticalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        value_list.changed.connect(self._on_filter_changed)
        panel.addWidget(value_list)

    def _header_menu(self) -> QMenu:
        """Rechtsklick auf die Kopfzeile: Spalten ein/aus in der gezeigten
        Reihenfolge, darunter "Spalten zuruecksetzen" (intern#300)."""
        menu = QMenu(self)
        header = self._table.horizontalHeader()
        for visual in range(header.count()):
            col = header.logicalIndex(visual)
            if col == 0:
                continue
            action = menu.addAction(_t(self._COLUMNS[col][1]))
            action.setCheckable(True)
            action.setChecked(not self._table.isColumnHidden(col))
            action.toggled.connect(lambda on, c=col: self.set_column_visible(c, on))
        menu.addSeparator()
        menu.addAction(_t("seq_columns_reset"), self._reset_columns)
        return menu

    def _on_header_menu(self, pos):
        menu = self._header_menu()
        menu.exec(self._table.horizontalHeader().mapToGlobal(pos))
        menu.deleteLater()

    def set_column_visible(self, col: int, on: bool):
        """Blendet eine Spalte ausser "Sequenz" ein/aus; bleibt in der INI."""
        if col == 0:
            return
        self._table.setColumnHidden(col, not on)
        self._save_header()
        if col == self._COL["beats"] and on:
            self._queue_beats(0, self._table.rowCount())

    def _restore_header(self) -> bool:
        """intern#300: Kopfzeile aus der INI ("Spaltenzahl:Base64"); False =
        Ausgangszustand noetig. Mit anderer Spaltenzahl (neue Version mit mehr
        Spalten) gilt der alte Zustand nicht, statt ihn halb zu uebernehmen."""
        if self._settings is None:
            return False
        count, _sep, state = str(
            ini_keys.get(self._settings, ini_keys.SEQ_HEADER_STATE)).partition(":")
        return count == str(len(self._COLUMNS)) and self._table.horizontalHeader(
            ).restoreState(QByteArray.fromBase64(state.encode()))

    def _save_header(self):
        if self._settings is not None:
            state = bytes(self._table.horizontalHeader().saveState().toBase64()).decode()
            self._settings.setValue(ini_keys.SEQ_HEADER_STATE,
                                    f"{len(self._COLUMNS)}:{state}")

    def _reset_columns(self, save=True):
        """Ausgangszustand: Sequenz, Typ, Schwierigkeit in dieser Reihenfolge.
        Ohne header_state gilt einmal noch das alte hidden_columns (Review #224)."""
        header = self._table.horizontalHeader()
        hidden = set(self._HIDDEN_AT_START)
        if not save and self._settings is not None:
            old = ini_keys.get(self._settings, ini_keys.SEQ_HIDDEN_COLUMNS)
            hidden |= {k for k in str(old).split(",") if k}
        for col, (name, _text, _sort, width) in enumerate(self._COLUMNS):
            header.moveSection(header.visualIndex(col), col)
            self._table.setColumnHidden(col, col != 0 and name in hidden)
            if col:
                header.setSectionResizeMode(col, QHeaderView.Interactive)
                self._table.setColumnWidth(col, width)
        if save:
            self._save_header()

    def _clear_value_list(self, value_list):
        if value_list.selected():
            value_list.set_selected([])
            self._on_filter_changed()

    # ---- Filterspalte ein/aus, neben oder ueber der Liste (intern#186) ----

    def set_filter_panel_open(self, on: bool):
        """Filterspalte auf- oder zuklappen; der Zustand bleibt in der INI."""
        self._panel_open = bool(on)
        if self._settings is not None:
            self._settings.setValue(ini_keys.SEQ_FILTER_PANEL_OPEN, self._panel_open)
        self._place_filter_panel()

    def filter_panel_open(self) -> bool:
        return self._panel_open

    def overlaying(self) -> bool:
        """intern#186: Liegt die Filterspalte gerade ueber der Liste?"""
        return self._panel_open and self.width() < self._OVERLAY_BELOW

    def _place_filter_panel(self):
        """Ausgeklappt und genug Platz: Spalte links neben der Liste (Rand der
        Liste). Zu schmal: die Spalte liegt ueber der Liste. Eingeklappt: nur
        die schmale Leiste, die Liste hat den Rest."""
        open_ = self._panel_open
        beside = open_ and not self.overlaying()
        self._filter_rail.setVisible(not beside)
        self._body.setContentsMargins(self._PANEL_WIDTH + 4 if beside else 0, 0, 0, 0)
        self._body.activate()
        panel = self._filter_panel
        panel.setVisible(open_)
        if open_:
            geo = self._body.geometry()
            panel.setGeometry(geo.x(), geo.y(), self._PANEL_WIDTH, geo.height())
            panel.raise_()

    def _update_filter_marks(self):
        """Anzahl aktiver Filter in Kopf und Leiste, "zuruecksetzen" nur dort,
        wo etwas gewaehlt ist."""
        flt = self.current_filter()
        n = sum(map(bool, (flt.contains, flt.limit is not None, flt.only,
                           flt.types, flt.difficulties, flt.tags, flt.text)))
        title = _t("seq_filter_panel")
        self._label_filter_title.setText(f"{title} ({n})" if n else title)
        self._rail_count.setText(str(n) if n else "")
        self._reset_all.setVisible(bool(n))
        for value_list, reset in self._value_resets:
            reset.setVisible(bool(value_list.selected()))

    def dock_minimum_width(self) -> int:
        """Review #224: Mindestbreite im Dock (main setzt sie nach _make_dock,
        das nur 50 px verlangt): so breit wie die ueberlagernde Filterspalte
        bzw. die umgebrochene Knopfzeile, damit keins davon abgeschnitten wird."""
        m = self.layout().contentsMargins()
        groups = (self._bar_notes, self._bar_edit)
        return m.left() + m.right() + max(
            self._PANEL_WIDTH, *(g.minimumSize().width() for g in groups))

    def actions_row_width(self) -> int:
        """intern#215: Breite aller Knoepfe in einer Zeile (beide Gruppen
        nebeneinander), unabhaengig davon, ob sie gerade umgebrochen sind."""
        return (self._bar_notes.minimumSize().width() + self._bar_actions.spacing()
                + self._bar_edit.minimumSize().width())

    def _wrap_bar(self):
        """Review #224: Passt die Leiste nicht mehr nebeneinander, rutschen die
        Knoepfe in eine zweite Zeile. Sonst bestimmte die Leiste die
        Mindestbreite, und ein schmales Dock erreichte _OVERLAY_BELOW nie.
        Massgeblich ist die volle Breite von Status und Anzahl (sizeHint): Der
        Statustext darf zwar schrumpfen, soll aber nicht abgeschnitten werden,
        solange die zweite Zeile ihn retten kann. Umbruch schon bei genau der
        Mindestbreite (<=): an ihr bleibt das Dock beim Ziehen stehen, erst
        danach kann es schmaler werden.

        intern#215: Reicht auch die zweite Zeile nicht fuer alle Knoepfe,
        rutscht die zweite Knopfgruppe in eine dritte Zeile."""
        m = self.layout().contentsMargins()
        row = self.actions_row_width()
        need = (m.left() + self._bar_info.sizeHint().width() + self._bar.spacing()
                + row + m.right())
        wrapped = self.width() <= need
        actions_wrapped = wrapped and self.width() <= m.left() + row + m.right()
        for lay, wrap in ((self._bar, wrapped), (self._bar_actions, actions_wrapped)):
            direction = QBoxLayout.TopToBottom if wrap else QBoxLayout.LeftToRight
            if lay.direction() != direction:
                lay.setDirection(direction)

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self._wrap_bar()
        self._place_filter_panel()

    # ---- Zoom ----

    def set_zoom(self, pct: int):
        """Setzt Zoom-Level ohne Schreiben in INI (fuer Restore beim Start)."""
        step = self._ZOOM_STEP     # alte INI-Werte (110 %) auf die Stufen runden
        pct = round(pct / step) * step
        self._zoom_pct = max(self._ZOOM_MIN, min(self._ZOOM_MAX, pct))
        self._apply_zoom()

    def _on_zoom_out(self):
        self.set_zoom(self._zoom_pct - self._ZOOM_STEP)

    def _on_zoom_in(self):
        self.set_zoom(self._zoom_pct + self._ZOOM_STEP)

    def _apply_zoom(self):
        font_size = max(8, int(12 * self._zoom_pct / 100))
        self._table.setStyleSheet(f"QTableWidget {{ font-size: {font_size}px; }}")
        self._combo_zoom.blockSignals(True)
        self._combo_zoom.setCurrentIndex(self._combo_zoom.findData(self._zoom_pct))
        self._combo_zoom.blockSignals(False)

    # ---- Filter ----

    def _get_limit_filter(self):
        """Gibt die max_teaching_order des Limit-Filters zurueck (oder None)."""
        idx = self._combo_limit.currentIndex()
        if idx <= 0:
            return None
        return self._combo_limit.itemData(idx, Qt.UserRole)

    def current_filter(self) -> SequenceFilter:
        """intern#186: Der ganze Filterzustand als ein Wert."""
        return SequenceFilter(
            contains=tuple(self._contains),
            contains_all=self._radio_all.isChecked(),
            limit=self._get_limit_filter(),
            only=self._check_only_program.isChecked(),
            types=frozenset(self._list_type.selected()),
            difficulties=frozenset(self._list_difficulty.selected()),
            tags=frozenset(self._list_tags.selected()),
            text=self._edit_text.text().strip(),
        )

    def get_contains_filter_text(self) -> str:
        """Anzeigetexte der Enthaelt-Figuren, mit "; " getrennt (leer = kein
        Filter). Figurennamen koennen Kommas enthalten, daher das Semikolon."""
        return "; ".join(self._contains.values())

    def contains_all(self) -> bool:
        """intern#186: Enthaelt verlangt alle Figuren (sonst eine davon)."""
        return self._radio_all.isChecked()

    def get_limit_filter_text(self) -> str:
        """Gibt den Anzeigetext des aktuellen Limit-Filters zurueck (leer = kein Filter)."""
        idx = self._combo_limit.currentIndex()
        if idx <= 0:
            return ""
        return self._combo_limit.itemText(idx)

    def _figures_by_name(self, text: str) -> dict:
        """Namen (mit ";" getrennt) -> {entity_id: name}; unbekannte fallen weg."""
        names = [n.strip() for n in (text or "").split(";") if n.strip()]
        by_name = {}
        for name, entity_id, _to in self._calls_for_current_bands(include_separators=False):
            by_name.setdefault(name, entity_id)
        return {by_name[n]: n for n in names if n in by_name}

    def set_contains_filter(self, text: str, all_: bool = None):
        """Setzt die Enthaelt-Figuren aus Anzeigetexten (mit ";" getrennt, leer =
        kein Filter) und laedt neu. all_ = UND (None: unveraendert)."""
        self._contains = self._figures_by_name(text)
        if all_ is not None:
            self._set_contains_mode(all_)
        self._show_contains()
        self._on_filter_changed()

    def set_limit_filter(self, text: str):
        """Setzt den Limit-Filter auf einen Eintrag mit passendem Text."""
        for i in range(self._combo_limit.count()):
            if self._combo_limit.itemText(i) == text:
                self._combo_limit.setCurrentIndex(i)
                return

    def set_type_filter(self, text: str) -> bool:
        """BL-181 A: Setzt den Typ-Filter auf genau diesen Typ (leer = alle).

        Rueckgabe True, wenn der Typ gefunden und gesetzt wurde. Ist der Typ
        nicht vorhanden, bleibt der Filter unveraendert und es wird False
        zurueckgegeben (der Aufrufer kann das protokollieren).
        """
        if text and text not in self._known_types:
            return False
        self._list_type.set_selected([text] if text else [])
        self._on_filter_changed()
        return True

    def set_limit_filter_by_to(self, to_value):
        """BL-132: Setzt den Limit-Filter anhand des Teaching-Order-Werts (UserRole).

        Wird aufgerufen wenn ein Tanzprogramm mit konfiguriertem Sequenz-Limit gewaehlt wird.
        Hat das Programm KEIN Sequenz-Limit (to_value None), bleibt der aktuell
        gewaehlte Limit-Filter unangetastet — ein manuell gesetztes Limit darf beim
        Programmwechsel nicht auf "Alle" zurueckgeworfen werden (sonst wirkt das
        Sync destruktiv fuer Nutzer ohne gepflegte sequence_limit_to-Werte).
        """
        if to_value is None:
            return
        for i in range(self._combo_limit.count()):
            if self._combo_limit.itemData(i, Qt.UserRole) == to_value:
                self._combo_limit.setCurrentIndex(i)
                return

    # --- BL-193..197: deterministische Filter-Setter fuer Rule-Aktionen ---
    # Jeder Setter setzt den Wert (per Text-Match, sonst "Alle") und loest
    # genau EIN _on_filter_changed() aus. Eine Regel setzt immer EINEN Wert.

    def rule_set_contains(self, text: str):
        """BL-193: Contains-Filter setzen (leer = kein Filter)."""
        self.set_contains_filter(text)

    def rule_set_limit(self, text: str):
        """BL-194: Limit-Filter setzen (leer = kein Filter)."""
        combo = self._combo_limit
        combo.blockSignals(True)
        idx = combo.findText(text) if text else 0
        combo.setCurrentIndex(max(idx, 0))
        combo.blockSignals(False)
        self._on_limit_changed()

    def rule_set_difficulty(self, text: str):
        """BL-196: Difficulty-Filter setzen (leer oder unbekannt = kein Filter)."""
        self._list_difficulty.set_selected(
            [text] if text in self._difficulty_order else [])
        self._on_filter_changed()

    def rule_set_tags(self, text: str):
        """BL-197: Tag-Filter setzen (leer oder unbekannt = kein Filter)."""
        self._list_tags.set_selected([text] if text in self._tag_order else [])
        self._on_filter_changed()

    def rule_set_only(self, enabled: bool):
        """BL-195: "Nur"-Filter (hoechster Call im Programm) umschalten."""
        self._check_only_program.blockSignals(True)
        self._check_only_program.setChecked(bool(enabled))
        self._check_only_program.blockSignals(False)
        self._on_filter_changed()

    # ---- Ganzer Filter als Shortcode (Review #224) ----
    # [sequence_view contains="A; B" contains_mode="and" limit="..." only=1
    #  type="..." difficulty="Easy; Hard" tags="..." text="..."]: Texte statt IDs, damit die
    # Notiz lesbar bleibt. Fehlt ein Schluessel, gibt es den Filter nicht, so
    # zeigt derselbe Shortcode immer dieselben Sequenzen.

    _FILTER_KEYS = ("contains", "contains_mode", "limit", "only", "type",
                    "difficulty", "tags", "text")

    def filter_shortcode_params(self) -> dict:
        """Der ganze Filter als Shortcode-Parameter. "only" steht immer drin:
        daran erkennt _shortcode_sequence_view einen Filter, auch einen leeren."""
        flt = self.current_filter()
        params = {}
        if flt.contains:
            params["contains"] = self.get_contains_filter_text()
            if flt.contains_all:
                params["contains_mode"] = "and"
        if flt.limit is not None:
            params["limit"] = self.get_limit_filter_text()
        params["only"] = int(flt.only)
        for key, value_list in (("type", self._list_type),
                                ("difficulty", self._list_difficulty),
                                ("tags", self._list_tags)):
            if value_list.selected():
                params[key] = "; ".join(value_list.selected())
        if flt.text:
            # Anfuehrungszeichen und ] beendeten den Shortcode
            params["text"] = "".join(c for c in flt.text if c not in "\"']")
        return params

    def apply_filter_params(self, params: dict) -> bool:
        """Setzt den ganzen Filter aus Shortcode-Parametern und laedt einmal neu.
        Ohne Filter-Schluessel (nur id=) bleibt der Filter: Rueckgabe False.
        Unbekannte Werte fallen weg."""
        if not any(k in params for k in self._FILTER_KEYS):
            return False

        def names(key):
            return [n.strip() for n in str(params.get(key) or "").split(";") if n.strip()]

        limit = str(params.get("limit") or "")
        self._combo_limit.blockSignals(True)
        self._combo_limit.setCurrentIndex(max(self._combo_limit.findText(limit), 0)
                                          if limit else 0)
        self._combo_limit.blockSignals(False)
        self._contains = self._figures_by_name(str(params.get("contains") or ""))
        self._set_contains_mode(params.get("contains_mode") == "and")
        self._check_only_program.blockSignals(True)
        self._check_only_program.setChecked(
            str(params.get("only", "")).lower() in ("1", "true"))
        self._check_only_program.blockSignals(False)
        for key, value_list, known in (("type", self._list_type, self._known_types),
                                       ("difficulty", self._list_difficulty,
                                        self._difficulty_order),
                                       ("tags", self._list_tags, self._tag_order)):
            value_list.set_selected([v for v in names(key) if v in known])
        self._set_text(str(params.get("text") or ""))
        self._show_contains()
        # Enthaelt-Vorschlaege bis zum Limit, Figuren dahinter fallen weg, laedt einmal
        self._on_limit_changed()
        return True

    # ---- Enthaelt (intern#186) ----

    def _on_contains_picked(self, idx):
        """Figur im Suchfeld gewaehlt: zur Enthaelt-Liste hinzu, Feld leeren."""
        if idx <= 0:
            return
        entity_id = self._combo_contains.itemData(idx, Qt.UserRole)
        name = self._combo_contains.itemText(idx)
        self._combo_contains.blockSignals(True)
        self._combo_contains.setCurrentIndex(0)
        self._combo_contains.setEditText("")
        self._combo_contains.blockSignals(False)
        if entity_id is None or entity_id in self._contains:
            return
        self._contains[entity_id] = name
        self._show_contains()
        self._on_filter_changed()

    def _remove_contains(self, entity_id):
        self._contains.pop(entity_id, None)
        self._show_contains()
        self._on_filter_changed()

    def _show_contains(self):
        """Gewaehlte Figuren als Zeilen mit x; "eine davon / alle" ab zwei."""
        while self._contains_rows.count():
            row = self._contains_rows.takeAt(0).widget()
            row.hide()               # sonst bis zum Loeschen sichtbar
            row.deleteLater()
        for entity_id, name in self._contains.items():
            row = QFrame()
            row.setObjectName("seqContainsChip")
            row.setStyleSheet(
                f"#seqContainsChip {{ background: {self._chip_bg};"
                f" border-left: 3px solid {self._link_color}; border-radius: 3px; }}")
            h = QHBoxLayout(row)
            h.setContentsMargins(6, 1, 1, 1)
            label = QLabel(name)
            label.setStyleSheet("background: transparent; font-weight: bold;")
            label.setWordWrap(True)
            h.addWidget(label, 1)
            x = QToolButton()
            x.setText("\u00d7")
            x.setAutoRaise(True)
            x.setFixedSize(22, 22)
            x.setStyleSheet("font-size: 16px; font-weight: bold;")
            x.setToolTip(_t("seq_contains_remove_tooltip"))
            x.clicked.connect(lambda _=False, e=entity_id: self._remove_contains(e))
            h.addWidget(x)
            self._contains_rows.addWidget(row)
        self._contains_mode.setVisible(len(self._contains) > 1)

    def _set_contains_mode(self, all_: bool):
        for r in (self._radio_any, self._radio_all):
            r.blockSignals(True)
        (self._radio_all if all_ else self._radio_any).setChecked(True)
        for r in (self._radio_any, self._radio_all):
            r.blockSignals(False)

    def _on_contains_mode(self, _on):
        if len(self._contains) > 1:
            self._on_filter_changed()

    def _on_limit_changed(self, _idx=None):
        """Enthaelt zeigt nur Figuren bis zum Limit (intern#186), dann neu laden.
        Gewaehlte Figuren hinter dem neuen Limit fallen weg (gaeben 0 Treffer)."""
        self._rebuild_contains_items()
        offered = {self._combo_contains.itemData(i)
                   for i in range(1, self._combo_contains.count())}
        if any(e not in offered for e in self._contains):
            self._contains = {e: n for e, n in self._contains.items() if e in offered}
            self._show_contains()
        self._on_filter_changed()

    def _on_program_ids_changed(self, _ids):
        """Neues Laden kostet Main-Thread-Zeit: per singleShot entkoppeln (Audio-
        Regel). Gerechnet wird mit der Wahl von dann, nicht mit dem Signalwert."""
        QTimer.singleShot(0, self._apply_session_programs)

    def _apply_session_programs(self):
        self.set_program_bands(program_selection.bands_for(
            self.db.get_all_dance_programs(), self._session.program_ids))

    def set_program_bands(self, bands, defer_load=False):
        """MS50: Setzt die Programm-Band-Menge der aktuellen Lokation (Mengen-Filter).

        bands = Menge von Band-Ganzzahlen (z.B. {10,20,30}) oder None/leer (kein
        Programm-Filter -> alle Sequenzen). Loest normal ein Neuladen aus.

        defer_load=True: nur Baender + Contains/Limit-Listen setzen, das (ggf.
        teure) Tabellen-Laden NICHT sofort ausloesen. Der Aufrufer laedt spaeter
        selbst (z.B. per load_sequences() nach window.show()) -> haelt den
        Startup-Cover-Compute vom kritischen Pfad fern (BL-201/Perf).
        """
        new = set(int(b) for b in bands) if bands else None
        if new == self._program_bands and not defer_load:
            return
        _t0 = perf_start()
        self._program_bands = new
        if not self._hold_hidden:
            self._show_hidden = False   # neue Tanzprogramm-Wahl greift wieder
            self._keep_hidden = False
        # MS50: Contains- und Limit-Liste an die neuen Baender knuepfen
        self._rebuild_limit_items()
        self._rebuild_contains_items()
        if not defer_load:
            self._on_filter_changed()
        perf_log(f"SeqFilter.set_program_bands({sorted(new) if new else None}): TOTAL", _t0)

    def _on_filter_changed(self, _idx=None):
        """Filter geaendert: Tabelle neu laden und SequenceView zuruecksetzen."""
        _t0 = perf_start()
        if not self._hold_hidden and not self._keep_hidden:
            self._show_hidden = False   # intern#119: Filterwechsel beendet das Aussetzen
        self._loaded_count = 0
        self._load_sequences(reset=True)
        _pt = perf_split("SeqFilter._on_filter_changed: load_sequences", _t0)
        if self.on_filter_changed_detail:
            self.on_filter_changed_detail()
            perf_split("SeqFilter._on_filter_changed: detail_callback", _pt)

    def reset_filters(self):
        """Setzt alle Filter auf 'Alle'/keiner und laedt neu (z.B. nach Neuanlage).

        Damit ist eine frisch erstellte Sequenz garantiert sichtbar, auch wenn
        zuvor ein Typ-/Level-Filter aktiv war.
        """
        self._clear_assignment_filters()
        for value_list in (self._list_type, self._list_difficulty, self._list_tags):
            value_list.set_selected([])
        self._set_text("")
        self._check_only_program.blockSignals(True)
        self._check_only_program.setChecked(False)
        self._check_only_program.blockSignals(False)
        self._on_filter_changed()

    def _set_text(self, text: str):
        """Freitext setzen ohne eigenes Neuladen (der Aufrufer laedt)."""
        self._text_timer.stop()
        self._edit_text.blockSignals(True)
        self._edit_text.setText(text)
        self._edit_text.blockSignals(False)

    def _clear_assignment_filters(self):
        """Enthaelt und Limit leeren, ohne Neuladen (die Filter, die an der
        Zuordnung haengen; intern#119)."""
        self._contains = {}
        self._combo_limit.blockSignals(True)
        self._combo_limit.setCurrentIndex(0)
        self._combo_limit.blockSignals(False)
        self._rebuild_contains_items()
        self._show_contains()

    @property
    def showing_hidden(self) -> bool:
        """intern#205: Ist "Auch ausgeblendete Sequenzen anzeigen" gerade aktiv?"""
        return self._show_hidden

    @property
    def including_hidden(self) -> bool:
        """intern#258: Stufe "immer anzeigen" gerade wirksam?"""
        return self._include_hidden

    @property
    def keeps_hidden_shown(self) -> bool:
        """intern#219: Bleiben ausgeblendete Sequenzen ueber den naechsten
        Filterwechsel hinaus in der Liste? Stufe "immer anzeigen" oder per
        Rechtsklick eingeblendet. Das kurze Einblenden nach dem Speichern im
        Editor zaehlt nicht, ebenso wenig die Stufe "Beim Start anzeigen":
        beide blenden ohne `keep` ein, der naechste Filterwechsel beendet es.
        Dann kommt der Hinweis bewusst, auch wenn die Sequenz gerade zu
        sehen ist."""
        return self._include_hidden or (self._show_hidden and self._keep_hidden)

    def set_including_hidden(self, on: bool):
        """intern#258: Rote Sequenzen dauerhaft in der Liste (Stufe 3) an/aus.

        Einmal eingeschaltet, schaltet der Rechtsklick diesen Zustand hin und
        her statt des voruebergehenden Aussetzens."""
        self._include_hidden = bool(on)
        if on:
            self._include_toggles = True
        self._on_filter_changed()

    @contextlib.contextmanager
    def holding_hidden(self):
        """intern#258: Filter- und Programmwechsel in diesem Block beenden das
        Aussetzen nicht (Regeln mit "App Started" gehoeren noch zum Start)."""
        self._hold_hidden = True
        try:
            yield
        finally:
            self._hold_hidden = False

    def show_hidden_sequences(self, keep: bool = False):
        """intern#119: Frisch importierte Sequenzen finden.

        keep=True (Rechtsklick, intern#186): bleibt ueber Filterwechsel, bis
        "ausblenden" oder eine neue Tanzprogramm-Wahl es beendet. Ohne keep
        (Start, nach Import/Editor) beendet es der naechste Filterwechsel.

        Hebt nur die Filter auf, die an der Zuordnung haengen (Enthaelt, Limit,
        Nur-Filter) und setzt die Tanzprogramm-Wahl fuer diese Liste aus. Typ,
        Schwierigkeit und Tags bleiben — der Caller weiss selbst, welche Art
        Sequenz er sucht. Laedt dann ALLE passenden Zeilen und springt ans Ende:
        die Liste ist nach id sortiert, die neuesten stehen also unten.
        """
        _t0 = perf_start()
        self._clear_assignment_filters()
        self._check_only_program.blockSignals(True)
        self._check_only_program.setChecked(False)
        self._check_only_program.blockSignals(False)
        self._set_sort("id", False)   # die neuesten stehen unten
        # Nach dem Zuruecksetzen setzen: _on_filter_changed wuerde es aufheben.
        self._show_hidden = True
        self._keep_hidden = keep
        self._load_sequences(reset=True, until=self._ALL_ROWS)
        if self.on_filter_changed_detail:
            self.on_filter_changed_detail()
        last = self._table.rowCount() - 1
        if last >= 0:
            self._table.selectRow(last)
            self._table.scrollToBottom()
        perf_log(f"SeqFilter.show_hidden_sequences: {last + 1} Zeilen", _t0)

    def hide_unmapped_sequences(self):
        """intern#156: Rueckweg aus show_hidden_sequences in den Startzustand.

        Die roten Sequenzen verschwinden wieder und die Tanzprogramm-Wahl der
        Session greift. Enthaelt und Limit leer, "Nur" wie beim Start (INI-Vorgabe).
        Typ, Schwierigkeit und Tags bleiben, wie beim Hinweg.
        """
        self._clear_assignment_filters()
        only_default = self._settings is not None and str(self._settings.value(
            "sequences/only_program_default", "false")).lower() == "true"
        self._check_only_program.blockSignals(True)
        self._check_only_program.setChecked(only_default)
        self._check_only_program.blockSignals(False)
        self._keep_hidden = False
        self._on_filter_changed()   # beendet _show_hidden und laedt neu

    def select_sequence(self, seq_id: int):
        """Markiert eine Sequenz in der Tabelle (falls geladen) und oeffnet sie
        im SequenzView. Laedt bei Bedarf weitere Bloecke nach, bis sie sichtbar
        ist oder das Ende erreicht wird."""
        seq_ids = self.get_filtered_seq_ids()
        if seq_id not in seq_ids:
            return
        target_idx = seq_ids.index(seq_id)

        # Bis zur Zielzeile nachladen — in EINER Abfrage statt Block fuer Block
        if self._loaded_count <= target_idx:
            self._load_sequences(reset=False, until=target_idx + 1)

        for r in range(self._table.rowCount()):
            it = self._table.item(r, 0)
            if it and it.data(Qt.UserRole) == seq_id:
                self._table.selectRow(r)
                self._table.scrollToItem(it)
                break

        if self.on_open_detail:
            self.on_open_detail(seq_ids, target_idx)

    def _current_filter_args(self) -> dict:
        """MS50: Filter-Parameter fuer ALLE Sequenz-Abfragen (Tabelle, Zaehler,
        Detail-IDs) — eine Quelle, damit die Pfade nicht auseinanderlaufen.
        Die Regel selbst steht in sequence_filter.filter_query_args."""
        return self._query_args(self.current_filter())

    def _query_args(self, flt) -> dict:
        return flt.query_args(bands=self._program_bands, show_hidden=self._show_hidden,
                              include_hidden=self._include_hidden)

    def _sorted_ids(self) -> list:
        """Alle gefilterten IDs in der Reihenfolge der Liste (Sortierung)."""
        sort, desc = self._sort
        return self.db.get_filtered_sequence_ids(
            sort=sort, descending=desc, **self._current_filter_args())

    # ---- Sortierung (intern#186) ----

    def _on_header_clicked(self, col):
        sort = self._COLUMNS[col][2]
        if sort is None:
            # Beats: Kein Pfeil, die Sortierung bleibt (Qt setzt ihn beim Klick um)
            self._set_sort(*self._sort, col=self._sort_col)
            return
        # Nochmal dieselbe Spalte = absteigend (Programm/Figur sortieren gleich,
        # starten aber je fuer sich aufsteigend)
        desc = self._sort == (sort, False) and self._sort_col == col and sort != "id"
        self._set_sort(sort, desc, col)
        self._loaded_count = 0
        self._load_sequences(reset=True)
        if self.on_filter_changed_detail:
            self.on_filter_changed_detail()

    def _set_sort(self, sort, desc, col=None):
        """col: geklickte Spalte; Programm und Hoechste Figur sortieren gleich."""
        self._sort = (sort, desc)
        if col is None:      # z. B. Filter aus einer Notiz: eine sichtbare Spalte
            cols = [c for c, column in enumerate(self._COLUMNS) if column[2] == sort]
            col = next((c for c in cols if not self._table.isColumnHidden(c)), cols[0])
        self._sort_col = col
        self._table.horizontalHeader().setSortIndicator(
            col, Qt.DescendingOrder if desc else Qt.AscendingOrder)

    # ---- Anzahl je Wert in der Filterspalte (intern#186) ----

    def _refresh_value_counts(self) -> int:
        """Typ, Schwierigkeit und Tags zeigen je Wert die Anzahl unter den
        uebrigen Filtern; Werte ohne Treffer verschwinden (keine Sackgassen).
        Eine Abfrage fuer alles; Rueckgabe = Gesamtzahl unter allen Filtern."""
        _t0 = perf_start()
        flt = self.current_filter()
        combos = self.db.get_filtered_value_combos(
            **self._query_args(flt.without_values()))
        total, types, difficulties, tags = value_counts(combos, flt)
        self._list_type.set_values(self._known_types, types)
        self._list_difficulty.set_values(self._difficulty_order, difficulties)
        self._list_tags.set_values(self._tag_order, tags)
        has_tags = bool(self._tag_order)
        self._list_tags.setVisible(has_tags)
        self._tags_none.setVisible(not has_tags)
        self._update_filter_marks()
        perf_log("SeqFilter._refresh_value_counts", _t0)
        return total

    # ---- Daten laden ----

    def load_sequences(self):
        """Laedt Sequenzen in die Tabelle (initialer Aufruf)."""
        self._loaded_count = 0
        self._load_sequences(reset=True)

    def _load_sequences(self, reset=False, until=None):
        """Laedt den naechsten Block Sequenzen (Lazy Loading).

        until: statt eines Blocks in EINER Abfrage so viele Zeilen nachladen,
        bis die Tabelle `until` Zeilen hat (_ALL_ROWS = alle). intern#119: ans
        Ende bzw. zu einer weit unten liegenden Sequenz springen, ohne Block
        fuer Block.
        """
        if self._loading:
            return
        self._loading = True
        _t0 = perf_start()

        args = self._current_filter_args()
        _pt = perf_split("SeqFilter._load: prep_filters", _t0)

        # intern#186: beim Neuladen kommt die Anzahl aus der Abfrage der
        # Filterspalte (eine teure Enthaelt-Abfrage weniger)
        self._total_count = (self._refresh_value_counts() if reset
                             else self.db.get_filtered_count(**args))
        _pt = perf_split(
            f"SeqFilter._load: count_query -> {self._total_count} "
            f"(bands={sorted(args['bands_filter']) if args['bands_filter'] else None}, "
            f"only={args['bands_below_filter'] is not None})", _pt)

        if reset:
            self._loaded_count = 0

        page = (self._PAGE_SIZE if until is None
                else max(0, min(until, self._total_count) - self._loaded_count))
        sort, desc = self._sort
        rows = self.db.get_filtered_sequences(
            limit=page, offset=self._loaded_count, sort=sort, descending=desc, **args)
        _pt = perf_split(f"SeqFilter._load: page_query -> {len(rows)} rows "
                        f"(offset={self._loaded_count})", _pt)

        if reset:
            self._beats_todo.clear()
            self._table.setUpdatesEnabled(False)
            self._table.setRowCount(0)
            self._table.setRowCount(len(rows))
            self._fill_rows(0, rows)
            self._table.setUpdatesEnabled(True)
        else:
            old_count = self._table.rowCount()
            self._table.setUpdatesEnabled(False)
            self._table.setRowCount(old_count + len(rows))
            self._fill_rows(old_count, rows)
            self._table.setUpdatesEnabled(True)
        self._queue_beats(self._table.rowCount() - len(rows), self._table.rowCount())

        _pt = perf_split("SeqFilter._load: fill_table", _pt)
        self._loaded_count += len(rows)
        self._update_status()
        perf_log("SeqFilter._load: TOTAL", _t0)
        self._loading = False

    def _fill_rows(self, start_idx: int, rows: list):
        """Fuellt Tabellenzeilen ab start_idx (Beats spaeter, _queue_beats)."""
        from sequence_mapper import get_figure_label, get_program_label
        # intern#119: Sequenzen mit Call-Texten ohne Zuordnung rot (Skin-Farbe),
        # Rechtsklick oeffnet das Call-Mapping. Einmal je Block statt je Zeile.
        unmapped_fg = QColor(self._skin_mgr.color("warning", "#ef4444")
                             if self._skin_mgr else "#ef4444")
        unmapped_tip = _t("sequences_unmapped_tooltip")
        # intern#186: alle Calls (auch ueber 15) fuer Text und Tooltip, eine Abfrage
        calls_by_id = self.db.get_sequence_call_texts_many(r[0] for r in rows)
        for i, row in enumerate(rows):
            table_idx = start_idx + i
            seq_id = row[0]
            fields = row[1:16]   # field_1 bis field_15
            max_to = row[17]     # max_teaching_order
            seq_type = row[18] if len(row) > 18 else ""    # type
            difficulty = row[19] if len(row) > 19 else ""  # difficulty

            # Sequenz-Spalte (col 0): Calls als Kette \u2014 seq_id als UserRole
            call_texts = calls_by_id.get(seq_id) or [f for f in fields if f]
            seq_text = " \u2192 ".join(call_texts)
            item_seq = QTableWidgetItem(seq_text)
            item_seq.setData(Qt.UserRole, seq_id)
            # intern#186: Tooltip = ganze Sequenz, eine Zeile je Call, nummeriert
            tip = "\n".join(f"{n}. {t}" for n, t in enumerate(call_texts, 1))
            # max_teaching_order NULL = mind. ein Call-Text ohne tanzbare Zuordnung
            if max_to is None:
                item_seq.setForeground(unmapped_fg)
                tip = f"{unmapped_tip}\n\n{tip}"
                item_seq.setData(self._ROLE_UNMAPPED, True)
            item_seq.setToolTip(tip)
            item_seq.setData(self._ROLE_CALLS, tuple(call_texts))
            self._table.setItem(table_idx, 0, item_seq)

            # Programm der hoechsten Figur
            if max_to is not None:
                program = get_program_label(max_to)
            else:
                program = row[16] or "?"  # level_original als Fallback
            cells = {"program": program, "type": seq_type or "",
                     "difficulty": difficulty or "",
                     "figure": get_figure_label(max_to, row[20]),
                     "calls": str(row[21]), "tags": row[22] or "", "beats": ""}
            for name, text in cells.items():
                self._table.setItem(table_idx, self._COL[name], QTableWidgetItem(text))

    # ---- Beats-Spalte (intern#300) ----

    def _queue_beats(self, start: int, end: int):
        """Beats der Zeilen start..end rechnen, nur bei sichtbarer Spalte. In
        Portionen per singleShot: ~0,2 ms je Zeile reines Python, 50 am Stueck
        laegen ueber der 5-ms-Grenze der Audio-Regel."""
        if self._table.isColumnHidden(self._COL["beats"]) or start >= end:
            return
        self._beats_todo.extend(range(start, end))
        if not self._beats_planned:
            self._beats_planned = True
            QTimer.singleShot(0, self, self._beats_step)

    def _beats_step(self):
        self._beats_planned = False
        if self._table.isColumnHidden(self._COL["beats"]):
            self._beats_todo.clear()
        rows = self._beats_todo[:self._BEATS_CHUNK]
        del self._beats_todo[:self._BEATS_CHUNK]
        if not rows:
            return
        _t0 = perf_start()
        if self._beat_table is None:      # einmal je Fenster, wie im Sequenz-Detail
            try:
                self._beat_table = beat_calc.BeatTable(self.db.get_call_timing_rows())
            except Exception as e:   # Liste ohne Beats statt Absturz
                print(f"[Sequences] Beat-Tabelle nicht lesbar: {e}")
                self._beat_table = beat_calc.BeatTable([])
        calls = {r: self._table.item(r, 0).data(self._ROLE_CALLS) or ()
                 for r in rows if self._table.item(r, 0)}
        figures = self.db.get_call_figures(tuple({t for c in calls.values() for t in c}))
        for r, texts in calls.items():
            info = beat_seq.sequence_info(self._beat_table, texts, figures,
                                          self._table.item(r, self._COL["type"]).text())
            item = self._table.item(r, self._COL["beats"])
            item.setText(beat_calc.fmt(info.total) if any(info.lines) else "")
            if info.light:
                item.setIcon(self._light_icon(info.light))
        perf_log(f"SeqFilter._beats_step ({len(rows)} Zeilen)", _t0)
        if self._beats_todo and not self._beats_planned:
            self._beats_planned = True
            QTimer.singleShot(0, self, self._beats_step)

    def _light_icon(self, light) -> QIcon:
        """Ampelpunkt wie in der Kopfzeile des Sequenz-Details; je Farbe einmal
        gemalt, die Farbe kommt jedes Mal frisch aus dem Skin."""
        key, fallback = _LIGHT_COLORS[light]
        color = self._skin_mgr.color(key, fallback) if self._skin_mgr and key else fallback
        if color not in self._light_icons:
            pix = QPixmap(10, 10)
            pix.fill(Qt.transparent)
            painter = QPainter(pix)
            painter.setRenderHint(QPainter.Antialiasing)
            painter.setPen(Qt.NoPen)
            painter.setBrush(QColor(color))
            painter.drawEllipse(0, 0, 10, 10)
            painter.end()
            self._light_icons[color] = QIcon(pix)
        return self._light_icons[color]

    def _update_status(self):
        """Aktualisiert die Statuszeile."""
        total_db = self.db.get_sequence_count()
        if self._total_count == total_db:
            text = _t("sequences_count", count=self._total_count)
        else:
            text = _t("sequences_filtered", filtered=self._total_count, total=total_db)
        if self._show_hidden and self._program_bands:
            text += " · " + _t("sequences_program_selection_suspended")
        elif self._include_hidden and not self._show_hidden:
            text += " · " + _t("sequences_including_hidden")
        self._label_status.setText(text)
        self._wrap_bar()          # laengerer Text: evtl. jetzt umbrechen

    # ---- Lazy Loading ----

    def _on_scroll(self, value):
        """Beim Scrollen ans Ende: naechsten Block nachladen."""
        if self._loading:
            return
        scrollbar = self._table.verticalScrollBar()
        if value >= scrollbar.maximum() - 5:
            if self._loaded_count < self._total_count:
                self._load_sequences(reset=False)

    # ---- Detail-Dock ----

    def _on_cell_clicked(self, row, _col):
        """Klick auf Zeile: SequenceViewWidget im Dock aktualisieren (BL-089).

        Shift-/Strg-Klick wird ignoriert — dann ist der Klick fuer die
        Mehrfach-Auswahl (Loeschen etc.) und soll das Detail-Fenster nicht
        umstellen.
        """
        mods = QApplication.keyboardModifiers()
        if mods & (Qt.ShiftModifier | Qt.ControlModifier):
            return
        item = self._table.item(row, 0)
        if not item:
            return
        seq_id = item.data(Qt.UserRole)
        if seq_id is None:
            return

        seq_ids = self._sorted_ids()
        if not seq_ids:
            return

        try:
            current_idx = seq_ids.index(seq_id)
        except ValueError:
            current_idx = 0

        if self.on_open_detail:
            self.on_open_detail(seq_ids, current_idx)

    def _on_context_menu(self, pos):
        menu = QMenu(self)
        # intern#119: auch ohne Zeile unter der Maus (leere Liste = genau der Fall,
        # in dem man seine frisch importierten Sequenzen sucht).
        # intern#156: im Zustand "alle anzeigen" stattdessen der Rueckweg.
        # intern#258: in Stufe 3 schaltet der Rechtsklick sie hin und her, auch
        # nach voruebergehendem Einblenden (Sequenz-Editor nach dem Speichern).
        if self._include_toggles:
            shown = self._include_hidden or self._show_hidden
            act_hidden = menu.addAction(_t(
                "ctx_hide_unmapped_sequences" if shown else "ctx_show_hidden_sequences"))
            act_hidden.triggered.connect(lambda *_: self.set_including_hidden(not shown))
        elif self._show_hidden:
            act_hidden = menu.addAction(_t("ctx_hide_unmapped_sequences"))
            act_hidden.triggered.connect(self.hide_unmapped_sequences)
        else:
            act_hidden = menu.addAction(_t("ctx_show_hidden_sequences"))
            act_hidden.triggered.connect(lambda *_: self.show_hidden_sequences(keep=True))
        item = self._table.itemAt(pos)
        id_item = self._table.item(self._table.row(item), 0) if item else None
        seq_id = id_item.data(Qt.UserRole) if id_item else None
        if seq_id is None:
            # intern#215: Anlegen auch auf leerer Stelle / in leerer Liste
            menu.addSeparator()
            self._add_new_sequence_action(menu)
            menu.exec(self._table.viewport().mapToGlobal(pos))
            return
        selected_ids = self._get_selected_seq_ids()
        # Wenn die Rechtsklick-Zeile nicht in der Selektion ist, nur sie nehmen
        if seq_id not in selected_ids:
            selected_ids = [seq_id]
        menu.addSeparator()
        # intern#119: rote Sequenz -> Call-Mapping auf ihre Call-Texte ohne Zuordnung.
        # Rot heisst nur max_to fehlt (auch ohne Call-Texte oder vor dem
        # Remapping): Eintrag nur, wenn es wirklich etwas zuzuordnen gibt.
        if (id_item.data(self._ROLE_UNMAPPED) and self.on_open_call_mapping
                and self.db.get_unmapped_call_texts_of_sequence(seq_id)):
            act_map = menu.addAction(_t("ctx_open_call_mapping_for_sequence"))
            act_map.triggered.connect(
                lambda: self._open_call_mapping_for_sequence(seq_id))
        act = menu.addAction(_t("ctx_add_to_notes"))
        act.triggered.connect(
            lambda: self.on_add_to_notes(seq_id) if self.on_add_to_notes else None)
        menu.addSeparator()
        # intern#215: direkt ueber "Loeschen": Neu, Bearbeiten (nur bei einer)
        self._add_new_sequence_action(menu)
        if len(selected_ids) == 1 and self.on_edit_sequence:
            act_edit = menu.addAction(_t("ctx_edit_sequence"))
            act_edit.triggered.connect(lambda: self.on_edit_sequence(seq_id))
        del_label = (_t("ctx_delete_sequence")
                     if len(selected_ids) == 1
                     else _t("ctx_delete_sequences_many", count=len(selected_ids)))
        del_act = menu.addAction(del_label)
        del_act.triggered.connect(
            lambda: self._delete_sequences_with_confirm(selected_ids))
        menu.exec(self._table.viewport().mapToGlobal(pos))

    def _add_new_sequence_action(self, menu):
        """intern#215: Rechtsklick-Eintrag "Neue Sequenz anlegen"."""
        if self.on_new_sequence:
            act = menu.addAction(_t("ctx_new_sequence"))
            act.triggered.connect(lambda *_: self._on_new_sequence())

    def _on_new_sequence(self):
        """intern#215: Sequenz-Editor leer oeffnen (wie Menue → Sequenz-Editor)."""
        if self.on_new_sequence:
            self.on_new_sequence()

    def _on_edit_selected(self):
        """intern#215: markierte Sequenz im Editor oeffnen (nur bei genau einer)."""
        ids = self._get_selected_seq_ids()
        if len(ids) == 1 and self.on_edit_sequence:
            self.on_edit_sequence(ids[0])

    def _open_call_mapping_for_sequence(self, seq_id):
        """intern#119: Call-Mapping oeffnen, gefiltert auf die Call-Texte dieser
        Sequenz ohne Zuordnung. Danach dieselbe Sequenz wieder markieren — sie
        ist dann (hoffentlich) nicht mehr rot."""
        texts = self.db.get_unmapped_call_texts_of_sequence(seq_id)
        if not texts:
            return
        self.on_open_call_mapping(texts)
        self.select_sequence(seq_id)

    # ---- Loeschen ----

    def _get_selected_seq_ids(self) -> list:
        """Liefert die Sequenz-IDs aller selektierten Zeilen (Multi-Select-fähig)."""
        ids = []
        for row in sorted({idx.row() for idx in self._table.selectionModel().selectedRows()}):
            id_item = self._table.item(row, 0)
            if id_item is None:
                continue
            seq_id = id_item.data(Qt.UserRole)
            if seq_id is not None:
                ids.append(seq_id)
        return ids

    def _update_selection_actions(self):
        """intern#186: +Notiz und Loeschen nur mit Markierung, mit Zaehler."""
        n = len(self._get_selected_seq_ids())
        self._btn_delete_seq.setEnabled(n > 0)
        self._btn_edit_seq.setEnabled(n == 1)
        self._btn_seq_to_notes.setEnabled(n > 0)
        self._label_selected.setText(_t("seq_selected_count", count=n) if n else "")
        self._wrap_bar()

    def _on_delete_selected(self):
        ids = self._get_selected_seq_ids()
        if not ids:
            return
        self._delete_sequences_with_confirm(ids)

    def _delete_sequences_with_confirm(self, seq_ids: list):
        """Loescht Sequenzen nach Rueckfrage. Aktualisiert Tabelle + SequenceView."""
        if not seq_ids:
            return
        if len(seq_ids) == 1:
            msg = _t("confirm_delete_sequence_one")
        else:
            msg = _t("confirm_delete_sequence_many", count=len(seq_ids))
        reply = QMessageBox.question(
            self, _t("delete_sequence_title"), msg,
            QMessageBox.Yes | QMessageBox.No, QMessageBox.No
        )
        if reply != QMessageBox.Yes:
            return
        deleted = self.db.delete_sequences(seq_ids)
        print(f"[Sequenzen] {deleted} geloescht: {seq_ids}")
        # Tabelle + Dropdowns neu laden
        self._populate_dropdowns()
        self.load_sequences()
        # Detail-View informieren (falls Callback gesetzt)
        if getattr(self, "on_sequences_deleted", None):
            self.on_sequences_deleted(seq_ids)

    def _on_seq_to_notes(self):
        """intern#186: jede markierte Sequenz als Shortcode in die Notizen."""
        if self.on_add_to_notes:
            for seq_id in self._get_selected_seq_ids():
                self.on_add_to_notes(seq_id)

    def _on_filter_to_notes(self):
        if self.on_add_filter_to_notes:
            self.on_add_filter_to_notes()

    def get_filtered_seq_ids(self) -> list:
        """Gibt die aktuell gefilterten Sequenz-IDs zurück (für Rule-Aktionen).
        Nutzt dieselbe zentrale Filter-Ableitung wie Tabelle/Zaehler."""
        _t0 = perf_start()
        res = self._sorted_ids()
        perf_log(f"SeqFilter.get_filtered_seq_ids: ids_query -> {len(res)}", _t0)
        return res

    def get_current_seq_idx(self) -> int:
        """Gibt den Index der aktuell markierten Tabellenzeile in den gefilterten IDs zurück."""
        seq_ids = self.get_filtered_seq_ids()
        row = self._table.currentRow()
        if row >= 0 and seq_ids:
            item = self._table.item(row, 0)
            if item:
                sel_id = item.data(Qt.UserRole)
                try:
                    return seq_ids.index(sel_id)
                except ValueError:
                    pass
        return 0

    # ---- Remapping ----

    def _on_remapping(self):
        """Remapping: max_teaching_order fuer alle Sequenzen neu berechnen."""
        if self.db.get_sequence_count() == 0:
            QMessageBox.warning(
                self, _t("remapping_title"),
                _t("remapping_no_sequences")
            )
            return

        reply = QMessageBox.question(
            self, _t("remapping_title"),
            _t("remapping_confirm"),
            QMessageBox.Yes | QMessageBox.No, QMessageBox.No
        )
        if reply != QMessageBox.Yes:
            return

        (self.on_remap or self._do_remapping)()   # P29MainWindow: Detail mitziehen
        stats = self.db.get_mapping_stats()
        QMessageBox.information(
            self, _t("remapping_done_title"),
            _t("remapping_done_msg",
               total=stats['total_unique_texts'],
               mapped=stats['mapped'],
               unmapped=stats['unmapped'],
               auto=stats['auto'],
               manual=stats['manual'],
               inferred=stats['inferred'])
        )

    def _do_remapping(self):
        """Baut fehlende Auto-Mappings neu und berechnet max_teaching_order neu."""
        self.db.backfill_auto_mappings(recompute=False)
        self.db.recompute_sequence_max_to()
        self._populate_dropdowns()
        self.load_sequences()
        print("[Sequenzen] Remapping: Auto-Mappings ergaenzt + max_teaching_order neu berechnet")

    def refresh_after_mapping(self):
        """intern#278: nach dem Call-Mapping. Die Schreibfunktionen der DB-Schicht
        haben Ebene und Figuren aller Sequenzen mit geaenderten Texten schon
        nachgezogen; hier nur Auto-Mappings ergaenzen (zieht ebenfalls nach) und
        die Anzeige neu laden. Kein globales recompute_sequence_max_to."""
        self.db.backfill_auto_mappings()
        self._populate_dropdowns()
        self.load_sequences()

    # ---- Dropdowns ----

    def _setup_search_combo(self, combo):
        """BL-190: Editierbare Combo als Suchfeld — Substring-Vervollstaendigung
        (nicht nur Wortanfang) und ein Clear-Button (x) im Feld.

        Der Clear-Button leert nur den Text; damit der Filter wirklich entfaellt,
        setzen wir bei leerem Text auf Index 0 (= "Alle"/"kein Limit") zurueck.
        """
        cpl = combo.completer()
        if cpl is not None:
            from PySide6.QtWidgets import QCompleter
            # PopupCompletion statt des Combo-Defaults InlineCompletion: Inline +
            # MatchContains ist kaputt — die Inline-Vervollstaendigung nimmt an, der
            # Treffer BEGINNE mit dem Getippten, bei "Thru" ist der Treffer aber
            # "Pass Thru". Das erzeugte im Feld Murks wie "Thru thru". Popup zeigt die
            # Substring-Treffer sauber als Liste; Enter uebernimmt den markierten Call.
            cpl.setCompletionMode(QCompleter.PopupCompletion)
            cpl.setFilterMode(Qt.MatchContains)
            cpl.setCaseSensitivity(Qt.CaseInsensitive)
        le = combo.lineEdit()
        if le is not None:
            le.setClearButtonEnabled(True)
            le.textChanged.connect(lambda text, c=combo: self._on_search_combo_cleared(c, text))

    def _on_search_combo_cleared(self, combo, text):
        """Wird der Text (per x-Button oder Loeschen) geleert, den Filter auf
        Index 0 zuruecksetzen — sonst bliebe die alte Auswahl aktiv."""
        if text == "" and combo.currentIndex() != 0:
            combo.setCurrentIndex(0)   # loest _on_filter_changed aus (Neuladen)

    def _calls_for_current_bands(self, include_separators: bool):
        """MS50: Figuren-Liste passend zu den aktuell gewaehlten Programm-Baendern
        (_program_bands), Regel in program_selection.calls_in_bands.
        Rueckgabe [(name, entity_id, to), ...] nach Teaching-Order sortiert."""
        from sequence_mapper import get_all_calls_sorted
        rows = program_selection.calls_in_bands(get_all_calls_sorted(self.db),
                                                self._program_bands)
        if not include_separators:
            rows = [r for r in rows if not r[0].startswith("--")]
        return rows

    def _rebuild_contains_items(self):
        """BL-190 + MS50: Fuellt das Enthaelt-Suchfeld mit den Figuren der gewaehlten
        Programme (Band-gefiltert, siehe _calls_for_current_bands) und ordnet Calls
        bis zur Programm-Grenze zuerst. intern#186: nur Figuren bis zum Limit
        (dahinter gaebe es keine Treffer); das Feld fuegt nur hinzu, die Wahl
        steht in self._contains.
        """
        _t0 = perf_start()
        calls = self._calls_for_current_bands(include_separators=False)
        _pt = perf_split(f"SeqFilter._rebuild_contains: get_calls -> {len(calls)}", _t0)

        limit = self._get_limit_filter()
        if limit is not None:
            calls = [c for c in calls if c[2] is None or c[2] <= limit]

        limit_to = self._program_sort_to
        if limit_to is not None:
            # stabile Sortierung: Gruppe 0 = im/unter dem Programm, Gruppe 1 = darueber.
            # Innerhalb der Gruppen bleibt die Teaching-Order-Reihenfolge erhalten.
            calls = sorted(calls, key=lambda c: 0 if (c[2] is not None and c[2] <= limit_to) else 1)

        self._combo_contains.blockSignals(True)
        self._combo_contains.clear()
        self._combo_contains.addItem("")      # Feld fuegt nur hinzu (Platzhaltertext)
        for name, entity_id, _to in calls:
            self._combo_contains.addItem(name, entity_id)
        self._combo_contains.setCurrentIndex(0)
        self._combo_contains.blockSignals(False)
        perf_split(f"SeqFilter._rebuild_contains: fill_combo ({len(calls)} items)", _pt)
        perf_log("SeqFilter._rebuild_contains: TOTAL", _t0)

    def _rebuild_limit_items(self):
        """MS50: Fuellt das Limit-Dropdown mit den Figuren der gewaehlten Programme
        (Band-gefiltert, inkl. Programm-Trenner). Die bisherige Auswahl bleibt ueber
        ihre Teaching-Order erhalten, falls sie noch in der Liste ist."""
        prev_to = None
        idx = self._combo_limit.currentIndex()
        if idx > 0:
            prev_to = self._combo_limit.itemData(idx, Qt.UserRole)
        calls = self._calls_for_current_bands(include_separators=True)
        self._combo_limit.blockSignals(True)
        self._combo_limit.clear()
        self._combo_limit.addItem(_t("limit_none"))
        restore_idx = 0
        for name, entity_id, to in calls:
            self._combo_limit.addItem(name, to)
            if prev_to is not None and to == prev_to:
                restore_idx = self._combo_limit.count() - 1
        self._combo_limit.setCurrentIndex(restore_idx)
        self._combo_limit.blockSignals(False)

    def set_program_sort_to(self, to_value):
        """BL-190: Setzt die Teaching-Order-Grenze des aktuellen Tanzprogramms
        (aus dance_programs.sequence_limit_to) und ordnet die Contains-Vorschlaege
        neu. Reine Sortier-Aenderung — kein Neuladen der Tabelle noetig."""
        if to_value == self._program_sort_to:
            return
        self._program_sort_to = to_value
        self._rebuild_contains_items()

    def _populate_dropdowns(self):
        """Baut die Filter-Listen auf (nach Import/Remapping)."""
        # Contains + Limit sind an die gewaehlten Programm-Baender geknuepft
        # (_calls_for_current_bands). Bei Programmwechsel werden sie ueber
        # set_program_bands neu gebaut.
        self._rebuild_limit_items()
        self._rebuild_contains_items()

        # Typ, Schwierigkeit und Tags behalten ihre Auswahl (intern#131: nach
        # "OK" im Call-Mapping muss dieselbe Sequenz wieder auffindbar sein),
        # soweit es die Werte noch gibt. Nur beim allerersten Aufbau greift der
        # Vorgabe-Typ "Singer".
        first = not self._known_types
        self._known_types = self.db.get_sequence_type_values()
        self._difficulty_order = self.db.get_sequence_difficulty_values()
        self._tag_order = self.db.get_sequence_tags_values()
        for value_list, known in ((self._list_type, self._known_types),
                                  (self._list_difficulty, self._difficulty_order),
                                  (self._list_tags, self._tag_order)):
            value_list.set_selected([v for v in value_list.selected() if v in known])
        if first and "Singer (Corner progression)" in self._known_types:
            self._list_type.set_selected(["Singer (Corner progression)"])
        # Anzahlen rechnet das folgende load_sequences (eine Abfrage statt zwei)

class _MappingHighlighter(QSyntaxHighlighter):
    """Faerbt jede Zeile (Block) nach ihrem Mapping-Zustand: gruen = gemappt,
    gelb = die Mustererkennung schlaegt noch fehlende Figuren vor (BL-210.12).

    Den Zustand liefert der Callback line_state(text) -> 'gruen'|'gelb'|None,
    den der Editor mit einem Cache versorgt.
    """

    def __init__(self, document, line_state):
        super().__init__(document)
        self._line_state = line_state
        gruen = QTextCharFormat()
        gruen.setBackground(QColor(46, 94, 46))   # dezentes Gruen
        gruen.setForeground(QColor(220, 255, 220))
        gelb = QTextCharFormat()
        gelb.setBackground(QColor(110, 90, 20))   # dezentes Gelb, gleich dunkel
        gelb.setForeground(QColor(255, 245, 205))
        self._fmts = {"gruen": gruen, "gelb": gelb}

    def highlightBlock(self, text: str):
        fmt = self._fmts.get(self._line_state(text)) if text.strip() else None
        if fmt is not None:
            self.setFormat(0, len(text), fmt)


class _CallListEdit(QPlainTextEdit):
    """Mehrzeiliges Call-Eingabefeld mit Doppelklick-Hook pro Zeile.

    Bei Doppelklick wird on_line_double_click(line_text) aufgerufen.
    Gibt der Callback True zurueck (z.B. weil ein Zuordnungs-Dialog geoeffnet
    wurde), entfaellt das normale Wort-Markieren.
    """

    def __init__(self, parent=None):
        super().__init__(parent)
        self.on_line_double_click = None

    def mouseDoubleClickEvent(self, event):
        cursor = self.cursorForPosition(event.position().toPoint())
        line = cursor.block().text().strip()
        if line and self.on_line_double_click:
            if self.on_line_double_click(line):
                return
        super().mouseDoubleClickEvent(event)


def _shorten_lines(lines: list, limit: int) -> list:
    """Kuerzt eine Zeilenliste fuer Meldungen auf `limit` Zeilen plus
    "... und N weitere" (intern#219).

    Gekuerzt wird erst ab zwei ueberzaehligen Zeilen: "... und 1 weitere"
    waere so lang wie die Zeile selbst, dann steht sie lieber ganz da."""
    if len(lines) <= limit + 1:
        return list(lines)
    return list(lines[:limit]) + [
        _t("seq_editor_save_suggestions_more", count=len(lines) - limit)]


class SequenceEditorDialog(QDialog):
    """Editor zum Erstellen und Bearbeiten von Sequenzen (BL-015).

    Aufbau:
      - Kopfbereich: Typ + Schwierigkeit (editierbare Dropdowns, mit
        vorhandenen Werten vorbefuellt)
      - Eingabe-Liste: ein Call pro Zeile (QPlainTextEdit). Diese Zeilen-
        Konvention ist die Basis fuer das spaetere Call-Mapping.
      - Buttons: + Neu, Speichern, Auf Duplikate pruefen, Schliessen

    Limit: max. 15 Calls pro Sequenz (DB-Schema field_1..field_15).
    Beim Speichern werden ueberzaehlige Zeilen abgewiesen.

    Per-Zeile-Mapping (BL-015 Ausbau): Jede Zeile, deren Call-Text bereits ein
    Mapping hat (oder exakt passt), wird gruen markiert, gelb, wenn die
    Mustererkennung noch fehlende Figuren vorschlaegt (BL-210.12). Doppelklick
    auf eine Zeile oeffnet den CallFiguresPickerDialog mit ihrer Figuren-Menge
    (BL-210.5). Typ ist Pflichtfeld.

    Args:
        db: SongDB
        parent: Eltern-Widget
        seq_id: Falls gesetzt, wird diese bestehende Sequenz geladen (Bearbeiten).
        on_saved: Callback on_saved(seq_id, was_new) nach erfolgreichem Speichern.
        keeps_hidden_shown: Callable -> bool (intern#219): zeigt die Sequenzliste
            ausgeblendete Sequenzen dauerhaft? Dann entfaellt der Hinweis, dass
            die gespeicherte bzw. gefundene Sequenz ausgeblendet ist.
    """

    MAX_CALLS = 15
    # intern#219: so viele Zeilen ohne Zuordnung nennt der Hinweis, dann "..."
    _HIDDEN_LINES = 10

    def __init__(self, db, parent=None, seq_id: int = None, on_saved=None,
                 keeps_hidden_shown=None):
        super().__init__(parent)
        self.db = db
        self._seq_id = seq_id              # None = Neuanlage
        self._on_saved = on_saved
        self._keeps_hidden_shown = keeps_hidden_shown
        self._map_cache = {}               # call_text -> 'gruen'|'gelb'|None
        self._matcher = None               # CallMatcher (lazy)
        self._lookups = None               # (exact_lookup, rest_lookup), lazy
        self.setWindowTitle(_t("seq_editor_title"))
        self.setMinimumSize(440, 480)
        self.setModal(True)
        self._build_ui()
        if seq_id is not None:
            self._load_sequence(seq_id)
        self._update_title()

    def _build_ui(self):
        layout = QVBoxLayout(self)
        layout.setSpacing(10)

        # --- Kopfbereich: Typ + Schwierigkeit ---
        head = QGroupBox(_t("seq_editor_head_group"))
        form = QFormLayout(head)

        self._combo_type = QComboBox()
        self._combo_type.setEditable(True)
        install_combo_click_to_open(self._combo_type)
        self._combo_type.setInsertPolicy(QComboBox.NoInsert)
        self._combo_type.addItem("")
        for t in self.db.get_sequence_type_values():
            self._combo_type.addItem(t)
        self._combo_type.setCurrentText("")
        form.addRow(_t("label_type"), self._combo_type)

        self._combo_difficulty = QComboBox()
        self._combo_difficulty.setEditable(True)
        install_combo_click_to_open(self._combo_difficulty)
        self._combo_difficulty.setInsertPolicy(QComboBox.NoInsert)
        self._combo_difficulty.addItem("")
        for d in self.db.get_sequence_difficulty_values():
            self._combo_difficulty.addItem(d)
        self._combo_difficulty.setCurrentText("")
        form.addRow(_t("label_difficulty"), self._combo_difficulty)

        # BL-191: frei vergebbarer Tag/Kategorie (Freitext mit Auto-Vervollstaendigung
        # ueber bereits genutzte Tags — verhindert leicht abweichende Schreibvarianten).
        self._combo_tags = QComboBox()
        self._combo_tags.setEditable(True)
        install_combo_click_to_open(self._combo_tags)
        self._combo_tags.setInsertPolicy(QComboBox.NoInsert)
        self._combo_tags.setToolTip(_t("seq_editor_tags_tooltip"))
        self._combo_tags.addItem("")
        for tg in self.db.get_sequence_tags_values():
            self._combo_tags.addItem(tg)
        self._combo_tags.setCurrentText("")
        form.addRow(_t("label_tags"), self._combo_tags)

        layout.addWidget(head)

        # --- Eingabe-Liste: ein Call pro Zeile ---
        hint = QLabel(_t("seq_editor_lines_hint"))
        hint.setWordWrap(True)
        hint.setStyleSheet("font-size: 11px; color: #888;")
        layout.addWidget(hint)

        self._edit_calls = _CallListEdit()
        self._edit_calls.setPlaceholderText(_t("seq_editor_placeholder"))
        self._edit_calls.on_line_double_click = self._handle_line_dblclick
        self._edit_calls.textChanged.connect(self._on_text_changed)
        layout.addWidget(self._edit_calls, 1)

        # Highlighter: gemappte Zeilen gruen
        self._highlighter = _MappingHighlighter(
            self._edit_calls.document(), self._line_state
        )
        # Debounce-Timer fuer das Neu-Hervorheben beim Tippen
        self._rehl_timer = QTimer(self)
        self._rehl_timer.setSingleShot(True)
        self._rehl_timer.setInterval(300)
        self._rehl_timer.timeout.connect(self._highlighter.rehighlight)

        self._lbl_count = QLabel()
        self._lbl_count.setStyleSheet("font-size: 11px; color: #999;")
        layout.addWidget(self._lbl_count)

        # --- Buttons ---
        # BL-191: autoDefault abschalten — sonst feuert ein Enter in einem der
        # editierbaren Combos (Typ/Difficulty/Tags) den ersten auto-default-Button
        # (+ Neu) und loest faelschlich den Verwerfen-Dialog aus.
        btn_row = QHBoxLayout()
        self._btn_new = QPushButton(_t("seq_editor_btn_new"))
        self._btn_new.setToolTip(_t("seq_editor_btn_new_tooltip"))
        self._btn_new.setAutoDefault(False)
        self._btn_new.setDefault(False)
        self._btn_new.clicked.connect(self._on_new)
        btn_row.addWidget(self._btn_new)

        self._btn_save = QPushButton(_t("seq_editor_btn_save"))
        self._btn_save.setStyleSheet("font-weight: bold;")
        self._btn_save.setAutoDefault(False)
        self._btn_save.setDefault(False)
        self._btn_save.clicked.connect(self._on_save)
        btn_row.addWidget(self._btn_save)

        self._btn_dup = QPushButton(_t("seq_editor_btn_dup"))
        self._btn_dup.setToolTip(_t("seq_editor_btn_dup_tooltip"))
        self._btn_dup.setAutoDefault(False)
        self._btn_dup.setDefault(False)
        self._btn_dup.clicked.connect(self._on_check_duplicate)
        btn_row.addWidget(self._btn_dup)

        btn_row.addStretch()

        btn_close = QPushButton(_t("btn_close"))
        btn_close.setAutoDefault(False)
        btn_close.setDefault(False)
        btn_close.clicked.connect(self.reject)
        btn_row.addWidget(btn_close)

        layout.addLayout(btn_row)
        self._update_line_count()

    # ---- Laden / Status ----

    def _load_sequence(self, seq_id: int):
        """Laedt eine bestehende Sequenz in die Felder (Bearbeiten-Modus)."""
        data = self.db.get_sequence_raw(seq_id)
        if not data:
            return
        self._combo_type.setCurrentText(data["seq_type"])
        self._combo_difficulty.setCurrentText(data["difficulty"])
        self._combo_tags.setCurrentText(data.get("tags", ""))
        calls = [f.strip() for f in data["fields"]
                 if f and f.strip() and f.strip() != "-"]
        self._edit_calls.setPlainText("\n".join(calls))
        self._update_line_count()

    def _update_title(self):
        if self._seq_id is None:
            self.setWindowTitle(_t("seq_editor_title"))
        else:
            self.setWindowTitle(_t("seq_editor_title_edit", id=self._seq_id))

    def _get_calls(self) -> list:
        """Liest die nicht-leeren Zeilen als Call-Liste."""
        text = self._edit_calls.toPlainText()
        return [ln.strip() for ln in text.splitlines() if ln.strip()]

    def _update_line_count(self):
        # Kein 15-Limit mehr — nur noch die Anzahl anzeigen (calls_json speichert
        # beliebig viele Calls; field_1..15 sind der Rueckwaerts-Mirror).
        n = len(self._get_calls())
        self._lbl_count.setText(_t("seq_editor_count_simple", count=n))
        self._lbl_count.setStyleSheet("font-size: 11px; color: #999;")

    # ---- Mapping-Markierung ----

    def _on_text_changed(self):
        """Bei Texteingabe: Zaehler aktualisieren + Neu-Hervorheben anstossen."""
        self._update_line_count()
        self._rehl_timer.start()

    def _matcher_obj(self):
        """Lazy CallMatcher ueber alle Teaching-Order-Calls."""
        if self._matcher is None:
            from sequence_mapper import CallMatcher
            self._matcher = CallMatcher(self.db.get_teaching_order_calls())
        return self._matcher

    def _exact_entity(self, text: str):
        """Gibt die entity_id zurueck, wenn der Text EXAKT (Score 1.0) zu einem
        bekannten Call passt — sonst None. Basis fuer Auto-Mapping."""
        score, eid = self._matcher_obj().suggest(text)
        if eid is not None and score >= 0.999:
            return eid
        return None

    def _suggest_set(self, key: str) -> list:
        """Mengen-Vorschlag der Mustererkennung (BL-210.12), [] ohne Vorschlag.

        Die Lookups entstehen beim ersten Aufruf (~7 ms auf der Prod-DB, einmal
        je Editor), also erst beim ersten Faerben, nicht schon im Konstruktor.
        """
        if self._lookups is None:
            self._lookups = figure_set_lookups(
                self.db.get_teaching_order_calls(),
                self.db.get_all_call_text_figures())
        return suggest_figure_set(key, *self._lookups)[0] or []

    def _line_state(self, text: str):
        """Zustand einer Zeile fuer den Highlighter (gecacht).

        'gelb': die Mustererkennung schlaegt Figuren vor, die noch nicht
        zugeordnet sind -- auch bei halber Zuordnung (BL-210.12). Doppelklick
        hakt sie im Picker mit an.
        'gruen': gemappt ODER exakter Treffer -- letzterer wird beim Speichern
        als 'auto'-Mapping persistiert.
        None: nichts erkannt.
        """
        key = text.strip()
        if not key:
            return None
        if key not in self._map_cache:
            current = self.db.get_call_text_figures(key)
            if not set(self._suggest_set(key)) <= set(current):
                state = "gelb"
            elif current or self._exact_entity(key) is not None:
                state = "gruen"
            else:
                state = None
            self._map_cache[key] = state
        return self._map_cache[key]

    def _persist_auto_mappings(self, calls: list):
        """Legt fuer exakte Treffer ohne Mapping-Zeile ein 'auto'-Mapping an.

        Wird beim Speichern aufgerufen, damit `recompute_sequence_max_to()`
        das Level berechnen kann. Unsichere/fuzzy Treffer bleiben unberuehrt.
        """
        for c in calls:
            key = c.strip()
            if not key:
                continue
            if self.db.get_entity_for_call_text(key) is not None:
                continue
            eid = self._exact_entity(key)
            if eid is not None:
                self.db.set_call_text_mapping(key, eid, mapped_by="auto")

    def _with_suggestion(self, key: str, current: list) -> list:
        """Bisherige Menge plus Mengen-Vorschlag, ohne Doppelte (BL-210.12).

        Vereinigung statt "Vorschlag nur ohne Zuordnung": eine halbe
        Alt-Zuordnung darf den Vorschlag nicht blockieren. Gemeinsam fuer
        Picker-Vorbelegung und Rueckfrage beim Speichern (intern#88).
        """
        return list(dict.fromkeys(current + self._suggest_set(key)))

    def _offer_suggested_sets(self, calls: list):
        """Rueckfrage beim Speichern (intern#88): Haben Zeilen noch einen
        Mengen-Vorschlag ('gelb'), fragt der Editor einmal, ob die Vorschlaege
        uebernommen werden. Ja schreibt je Call-Text die bisherige Menge plus
        den Vorschlag als mapped_by='inferred' (eine Transaktion); Nein
        schreibt nichts. Ohne gelbe Zeile keine Rueckfrage.
        """
        yellow = [k for k in dict.fromkeys(c.strip() for c in calls)
                  if k and self._line_state(k) == "gelb"]
        if not yellow:
            return
        current = {k: self.db.get_call_text_figures(k) for k in yellow}
        pairs = [(k, self._with_suggestion(k, current[k])) for k in yellow]
        added = [(k, [eid for eid in figures if eid not in current[k]])
                 for k, figures in pairs]
        if not self._confirm_suggested_sets(added):
            return
        self.db.set_call_text_figures_bulk(pairs, mapped_by="inferred")
        # Die neuen Mengen koennen ueber rest_lookup andere Zeilen aendern
        self._lookups = None
        self._map_cache.clear()
        self._highlighter.rehighlight()

    # Mehr Call-Texte stehen gekuerzt in der Rueckfrage, alle im Detailbereich
    _SUGGESTION_LINES = 10

    def _picker_entities(self):
        """(entity_list, eid_to_label, eid_min_to) wie im Picker -- siehe
        picker_entities_from_to_calls()."""
        return picker_entities_from_to_calls(self.db.get_teaching_order_calls())

    def _confirm_suggested_sets(self, added: list) -> bool:
        """Rueckfrage zu _offer_suggested_sets: je Call-Text eine Zeile mit
        den Figuren, die dazukommen (intern#88). Eine Zuordnung gilt fuer die
        ganze Datenbank -- der Nutzer soll sehen, was er uebernimmt.

        added: [(call_text, [entity_id, ...]), ...] -- nur die neuen Figuren.
        """
        # Namen wie im Picker (ein Lookup fuer alle Zeilen)
        _entities, names, _min_to = self._picker_entities()
        lines =[f"{key}  →  + {', '.join(names.get(e, e) for e in eids)}"
                 for key, eids in added]
        shown = _shorten_lines(lines, self._SUGGESTION_LINES)
        question = (_t("seq_editor_save_suggestions_one") if len(lines) == 1
                    else _t("seq_editor_save_suggestions", count=len(lines)))
        with owned_dialog(QMessageBox(QMessageBox.Question, _t("seq_editor_title"),
                                      question + "\n\n" + "\n".join(shown),
                                      QMessageBox.Yes | QMessageBox.No, self)) as box:
            # Call-Texte sind Nutzereingaben: '<...>' nie als Rich Text deuten
            box.setTextFormat(Qt.PlainText)
            box.setDefaultButton(QMessageBox.Yes)
            if len(shown) < len(lines):      # gekuerzt: alle im Detailbereich
                box.setDetailedText("\n".join(lines))
            return box.exec() == QMessageBox.Yes

    def _handle_line_dblclick(self, line: str) -> bool:
        """Doppelklick auf eine Zeile: Figuren-Picker oeffnen (BL-210.5).

        Immer, auch bei vorhandener Zuordnung: sonst kaeme man an eine fertige
        (womoeglich unvollstaendige) Menge nicht mehr heran. Vorbelegt mit der
        aktuellen Menge plus dem Mengen-Vorschlag der Mustererkennung
        (BL-210.12); ohne beides mit dem Matcher-Vorschlag. OK schreibt die
        Menge (mapped_by='manual'), Abbrechen schreibt nichts.

        Returns True, wenn der Doppelklick behandelt wurde (normales
        Wort-Markieren unterdruecken); False bei leerer Zeile.
        """
        key = line.strip()
        if not key:
            return False
        if self.db.get_teaching_order_count() == 0:
            QMessageBox.warning(self, _t("seq_map_picker_title"),
                                _t("call_mapping_no_to_calls"))
            return True
        current = self.db.get_call_text_figures(key)
        # Der Nutzer sieht im Picker, was dazukommt, und bestaetigt oder nicht.
        selected = self._with_suggestion(key, current)
        if not selected:
            # Ohne Zuordnung und ohne Muster den Matcher-Vorschlag vorab anhaken
            _score, suggested = self._matcher_obj().suggest(key)
            selected = [suggested] if suggested is not None else []
        # intern#87: pro entity_id nur ein Eintrag, Label ohne [Programm] -
        # dieselbe Dedup wie im Call-Mapping-Dialog.
        entities, _labels, _min_to = self._picker_entities()
        with owned_dialog(CallFiguresPickerDialog(entities, selected=selected, parent=self,
                                                  unknown_ids=self.db.unknown_figures(selected))) as dlg:
            dlg.setWindowTitle(_t("seq_map_picker_text", text=key))
            if dlg.exec() != QDialog.Accepted:
                return True
            ids = dlg.selected_entity_ids()
        if set(ids) != set(current):
            # Nur bei geaenderter Menge schreiben: sonst wuerde aus 'auto' ein
            # 'manual' und der Cover-Cache verworfen. Leere Auswahl entfernt
            # eine bestehende Zuordnung (wie im Call-Mapping).
            self.db.set_call_text_figures(key, ids, mapped_by="manual")
            # Die neue Menge kann ueber rest_lookup auch andere Zeilen aendern
            # ('Touch 1/4' zugeordnet -> 'Heads Touch 1/4 & Roll' wird gelb)
            self._lookups = None
            self._map_cache.clear()
        # Cache verwerfen und neu hervorheben -> Zeile faerbt neu
        self._map_cache.pop(key, None)
        self._highlighter.rehighlight()
        return True

    # ---- Aktionen ----

    def _on_new(self):
        """Formular fuer eine neue Sequenz leeren."""
        if self._get_calls():
            reply = QMessageBox.question(
                self, _t("seq_editor_title"),
                _t("seq_editor_new_confirm"),
                QMessageBox.Yes | QMessageBox.No, QMessageBox.No
            )
            if reply != QMessageBox.Yes:
                return
        self._seq_id = None
        self._combo_type.setCurrentText("")
        self._combo_difficulty.setCurrentText("")
        self._edit_calls.clear()
        self._edit_calls.setFocus()
        self._update_title()
        self._update_line_count()

    def _on_check_duplicate(self):
        """Prueft, ob die aktuelle Eingabe bereits als Sequenz existiert."""
        calls = self._get_calls()
        if not calls:
            QMessageBox.information(self, _t("seq_editor_btn_dup"),
                                    _t("seq_editor_empty"))
            return
        dup_id = self.db.find_sequence_by_fields(calls, exclude_id=self._seq_id)
        if dup_id is None:
            QMessageBox.information(self, _t("seq_editor_btn_dup"),
                                    _t("seq_editor_dup_none"))
        else:
            # intern#219: ausgeblendet? Sonst glaubt man an einen Fehler.
            text = html.escape(_t("seq_editor_dup_found", id=dup_id))
            if self._unmapped_texts_if_hidden(dup_id):
                text += "<br><br>" + html.escape(_t(
                    "seq_editor_dup_hidden",
                    show_hidden=_t("ctx_show_hidden_sequences")))
            QMessageBox.warning(self, _t("seq_editor_btn_dup"), f"<p>{text}</p>")

    def _unmapped_texts_if_hidden(self, seq_id: int) -> list:
        """intern#219: Zeilen ohne Zuordnung, wenn die Sequenz deshalb in der
        Liste ausgeblendet ist; leer, wenn sie dort zu sehen ist (alles
        zugeordnet oder die Liste zeigt ausgeblendete dauerhaft)."""
        if self._keeps_hidden_shown is not None and self._keeps_hidden_shown():
            return []
        return self.db.get_unmapped_call_texts_of_sequence(seq_id)

    def _saved_message(self, seq_id: int) -> str:
        """intern#219: Text nach dem Speichern. Ist die Sequenz ausgeblendet,
        nennt er die Zeilen ohne Zuordnung und die Wege, sie zu sehen.

        Als Rich Text mit escapten Call-Texten: die statische Meldung raeumt
        sich selbst ab, kennt aber kein PlainText, und '<' im Call-Text darf
        nicht als Tag gelten."""
        texts = self._unmapped_texts_if_hidden(seq_id)
        if not texts:
            return _t("seq_editor_saved")
        lines = [html.escape(t)
                 for t in _shorten_lines(texts, self._HIDDEN_LINES)]
        # Beschriftungen aus ihren eigenen Keys: benennt jemand sie um,
        # bleibt der Hinweis von selbst richtig
        howto = _t("seq_editor_saved_hidden_howto",
                   show_hidden=_t("ctx_show_hidden_sequences"),
                   setting=_t("setting_label_sequences_hidden_sequences_mode"),
                   always=_t("hidden_sequences_mode_always"))
        parts = [html.escape(text).replace("\n", "<br>") for text in (
            _t("seq_editor_saved"), _t("seq_editor_saved_hidden"), howto)]
        return (f"<p>{parts[0]}</p><p>{parts[1]}</p>"
                f"<p>{'<br>'.join(lines)}</p><p>{parts[2]}</p>")

    def _on_save(self):
        """Speichert die Sequenz (Neuanlage oder Update)."""
        calls = self._get_calls()
        if not calls:
            QMessageBox.warning(self, _t("seq_editor_title"),
                                _t("seq_editor_empty"))
            return
        # Kein 15-Call-Limit mehr: calls_json speichert die volle Liste
        # (field_1..15 bleiben als Mirror). Siehe docs/seq_calls_json_umbau.md.

        seq_type = self._combo_type.currentText().strip()
        difficulty = self._combo_difficulty.currentText().strip()
        tags = self._combo_tags.currentText().strip()

        # Typ ist Pflichtfeld
        if not seq_type:
            QMessageBox.warning(self, _t("seq_editor_title"),
                                _t("seq_editor_type_required"))
            self._combo_type.setFocus()
            return

        # Gelbe Zeilen: Mengen-Vorschlaege nach Rueckfrage uebernehmen
        # (intern#88) -- vor dem Speichern, damit das Level sie schon sieht
        self._offer_suggested_sets(calls)
        # Exakte Treffer als 'auto'-Mapping sichern, damit das Level berechnet wird
        self._persist_auto_mappings(calls)

        was_new = self._seq_id is None
        if was_new:
            new_id = self.db.insert_sequence(calls, level_original="",
                                             seq_type=seq_type,
                                             difficulty=difficulty, tags=tags)
        else:
            new_id = self._seq_id
            self.db.update_sequence(self._seq_id, calls, level_original="",
                                    seq_type=seq_type, difficulty=difficulty,
                                    tags=tags)

        if self._on_saved:
            self._on_saved(new_id, was_new)

        QMessageBox.information(self, _t("seq_editor_title"),
                                self._saved_message(new_id))
        # Nach Neuanlage gleich fuer den naechsten Datensatz leeren
        if was_new:
            self._combo_type.setCurrentText(seq_type)
            self._combo_difficulty.setCurrentText(difficulty)
            self._combo_tags.setCurrentText(tags)
            self._edit_calls.clear()
            self._edit_calls.setFocus()
            self._update_line_count()


class SequenceImportDialog(QDialog):
    """Universeller Sequenz-Import (BL-098).

    Oberflaeche vor sequence_import (Format-Erkennung, Parser, Schreibweise):
    Vorschau, Bulk-Override fuer Typ/Schwierigkeit und Duplikat-Erkennung.

    Quellen-Modus pro Meta-Feld:
      - "Bulk" (Standard): Alle importierten Sequenzen bekommen den im
        Dialog gewaehlten Wert.
      - "Aus Datei": Nur verfuegbar wenn das Format pro Sequenz Werte
        liefert (JSON, CSDS). Bulk-Wert wird als Fallback genutzt, wenn
        die Datei fuer eine Sequenz keinen Wert hat.
    """

    FMT_AUTO = "auto"

    SRC_BULK = "bulk"
    SRC_FILE = "file"

    PREVIEW_BLOCKS = 3

    def __init__(self, db, settings, parent=None):
        super().__init__(parent)
        self.db = db
        self._settings = settings  # App-INI (intern#136)
        self._paths = []
        self._detected_format = None  # FMT_* nach Datei-Auswahl
        self._parsed = []  # list[dict]: calls, seq_type, difficulty, level, source_id
        self._inserted_count = 0
        self._skipped_dupes = 0
        self.setWindowTitle(_t("seq_import_title"))
        self.setModal(True)
        self.resize(750, 700)
        self._build_ui()
        self._update_meta_widgets()
        self._update_preview()
        self._update_button_state()

    # ---- UI ----

    def _build_ui(self):
        layout = QVBoxLayout(self)
        layout.setSpacing(10)

        # --- Datei-Auswahl ---
        file_row = QHBoxLayout()
        file_row.addWidget(QLabel(_t("seq_import_file")))
        self._edit_path = QLineEdit()
        self._edit_path.setReadOnly(True)
        file_row.addWidget(self._edit_path, 1)
        btn_browse = QPushButton("...")
        btn_browse.setObjectName("fileBtn")
        btn_browse.setFixedWidth(36)
        btn_browse.clicked.connect(self._on_browse)
        file_row.addWidget(btn_browse)
        layout.addLayout(file_row)

        # --- Format-Erkennung + Override ---
        fmt_row = QHBoxLayout()
        fmt_row.addWidget(QLabel(_t("seq_import_format")))
        self._label_detected = QLabel("—")
        self._label_detected.setStyleSheet("font-weight: bold;")
        fmt_row.addWidget(self._label_detected, 1)

        fmt_row.addWidget(QLabel(_t("seq_import_override")))
        self._combo_format = QComboBox()
        self._combo_format.addItem(_t("seq_fmt_auto"), self.FMT_AUTO)
        self._combo_format.addItem(_t("seq_fmt_mdb"), seq_import.FMT_MDB)
        self._combo_format.addItem(_t("seq_fmt_json"), seq_import.FMT_JSON)
        self._combo_format.addItem(_t("seq_fmt_csds"), seq_import.FMT_CSDS)
        self._combo_format.addItem(_t("seq_fmt_freetext"), seq_import.FMT_FREETEXT)
        self._combo_format.currentIndexChanged.connect(self._on_format_changed)
        fmt_row.addWidget(self._combo_format)
        layout.addLayout(fmt_row)

        # --- Typ + Schwierigkeit mit Quellen-Schalter ---
        meta_form = QFormLayout()
        meta_form.setLabelAlignment(Qt.AlignRight)

        type_row = QHBoxLayout()
        self._combo_type_src = QComboBox()
        self._combo_type_src.addItem(_t("seq_import_src_bulk"), self.SRC_BULK)
        self._combo_type_src.addItem(_t("seq_import_src_file"), self.SRC_FILE)
        self._combo_type_src.currentIndexChanged.connect(self._update_preview)
        self._combo_type_src.currentIndexChanged.connect(self._update_button_state)
        self._combo_type_src.setFixedWidth(160)
        type_row.addWidget(self._combo_type_src)
        self._combo_type = QComboBox()
        self._combo_type.setEditable(True)
        install_combo_click_to_open(self._combo_type)
        self._combo_type.setInsertPolicy(QComboBox.NoInsert)
        self._combo_type.addItem("")
        for t in self.db.get_sequence_type_values():
            self._combo_type.addItem(t)
        self._combo_type.setCurrentText("")
        self._combo_type.currentTextChanged.connect(self._update_preview)
        self._combo_type.currentTextChanged.connect(self._update_button_state)
        type_row.addWidget(self._combo_type, 1)
        meta_form.addRow(_t("label_type") + " *", type_row)

        diff_row = QHBoxLayout()
        self._combo_diff_src = QComboBox()
        self._combo_diff_src.addItem(_t("seq_import_src_bulk"), self.SRC_BULK)
        self._combo_diff_src.addItem(_t("seq_import_src_file"), self.SRC_FILE)
        self._combo_diff_src.currentIndexChanged.connect(self._update_preview)
        self._combo_diff_src.setFixedWidth(160)
        diff_row.addWidget(self._combo_diff_src)
        self._combo_difficulty = QComboBox()
        self._combo_difficulty.setEditable(True)
        install_combo_click_to_open(self._combo_difficulty)
        self._combo_difficulty.setInsertPolicy(QComboBox.NoInsert)
        self._combo_difficulty.addItem("")
        for d in self.db.get_sequence_difficulty_values():
            self._combo_difficulty.addItem(d)
        self._combo_difficulty.setCurrentText("")
        self._combo_difficulty.currentTextChanged.connect(self._update_preview)
        diff_row.addWidget(self._combo_difficulty, 1)
        meta_form.addRow(_t("label_difficulty"), diff_row)

        # Gross-/Kleinschreibung der Call-Texte (Standard: wie im Text)
        self._combo_case = QComboBox()
        self._combo_case.addItem(_t("seq_import_case_asis"),  seq_import.CASE_ASIS)
        self._combo_case.addItem(_t("seq_import_case_upper"), seq_import.CASE_UPPER)
        self._combo_case.addItem(_t("seq_import_case_title"), seq_import.CASE_TITLE)
        self._combo_case.setCurrentIndex(0)
        self._combo_case.currentIndexChanged.connect(self._update_preview)
        meta_form.addRow(_t("seq_import_case_label"), self._combo_case)

        layout.addLayout(meta_form)

        # --- Vorschau ---
        layout.addWidget(QLabel(_t("seq_import_preview")))
        self._preview = QTextBrowser()
        self._preview.setStyleSheet(
            "QTextBrowser { background-color: white; color: black; }"
        )
        layout.addWidget(self._preview, 1)

        # --- Optionen + Status ---
        self._chk_dedup = QCheckBox(_t("seq_import_dedup"))
        self._chk_dedup.setChecked(True)
        self._chk_dedup.stateChanged.connect(self._update_preview)
        layout.addWidget(self._chk_dedup)

        self._status_label = QLabel("")
        self._status_label.setStyleSheet("color: #555; font-size: 11px;")
        layout.addWidget(self._status_label)

        # --- Buttons ---
        btn_row = QHBoxLayout()
        btn_row.addStretch()
        self._btn_import = QPushButton(_t("btn_import"))
        self._btn_import.setEnabled(False)
        self._btn_import.clicked.connect(self._on_import)
        btn_row.addWidget(self._btn_import)
        btn_cancel = QPushButton(_t("btn_cancel"))
        btn_cancel.clicked.connect(self.reject)
        btn_row.addWidget(btn_cancel)
        layout.addLayout(btn_row)

    # ---- Datei-Auswahl ----

    def _on_browse(self):
        settings = self._settings
        last_dir = str(settings.value("sequences/universal_import_dir", ""))
        if not last_dir or not os.path.isdir(last_dir):
            last_dir = os.path.expanduser("~")
        paths, _ignored = QFileDialog.getOpenFileNames(
            self, _t("seq_import_dialog_select"), last_dir,
            _t("seq_import_filter")
        )
        if not paths:
            return
        settings.setValue("sequences/universal_import_dir",
                          os.path.dirname(paths[0]))
        self._paths = paths
        # Anzeige: erste Datei + Anzahl
        if len(paths) == 1:
            self._edit_path.setText(paths[0])
        else:
            self._edit_path.setText(
                f"{paths[0]}  (+{len(paths) - 1})"
            )
        self._reparse()

    def _on_format_changed(self, *_args):
        if self._paths:
            self._reparse()

    def _reparse(self):
        """Erkennt Format (falls Auto) und parst alle gewaehlten Dateien."""
        override = self._combo_format.currentData()
        if override == self.FMT_AUTO:
            fmt = seq_import.detect_format(self._paths[0]) if self._paths else None
        else:
            fmt = override
        self._detected_format = fmt

        # Label aktualisieren
        if fmt is None:
            self._label_detected.setText("—")
        else:
            self._label_detected.setText(self._format_label(fmt))

        # Parsen
        if not self._paths or fmt is None:
            self._parsed = []
        else:
            try:
                self._parsed = seq_import.parse_files(self._paths, fmt)
            except Exception as e:
                QMessageBox.warning(self, _t("seq_import_title"),
                                    _t("seq_import_parse_error", error=str(e)))
                self._parsed = []

        # MDB: nur erste Datei wird genutzt — Hinweis falls mehrere gewaehlt
        if fmt == seq_import.FMT_MDB and len(self._paths) > 1:
            QMessageBox.information(self, _t("seq_import_title"),
                                    _t("seq_import_mdb_only_first"))

        self._update_meta_widgets()
        self._update_preview()
        self._update_button_state()

    def _format_label(self, fmt: str) -> str:
        return {
            seq_import.FMT_MDB:      _t("seq_fmt_mdb"),
            seq_import.FMT_JSON:     _t("seq_fmt_json"),
            seq_import.FMT_CSDS:     _t("seq_fmt_csds"),
            seq_import.FMT_FREETEXT: _t("seq_fmt_freetext"),
        }.get(fmt, "—")

    # ---- Meta-Aufloesung (Bulk vs. aus Datei) ----

    def _has_meta_in_file(self) -> tuple:
        """Returns (has_type, has_diff) — gibt es im Parser-Output Werte?"""
        if not self._parsed:
            return False, False
        has_type = any(s.get("seq_type") for s in self._parsed)
        has_diff = any(s.get("difficulty") for s in self._parsed)
        return has_type, has_diff

    def _update_meta_widgets(self):
        """Aktiviert/Deaktiviert die "Aus Datei"-Optionen je nach Format."""
        has_type, has_diff = self._has_meta_in_file()
        # Type-Quelle
        type_src_model = self._combo_type_src.model()
        type_src_model.item(1).setEnabled(has_type)
        if not has_type and self._combo_type_src.currentData() == self.SRC_FILE:
            self._combo_type_src.setCurrentIndex(0)
        # Difficulty-Quelle
        diff_src_model = self._combo_diff_src.model()
        diff_src_model.item(1).setEnabled(has_diff)
        if not has_diff and self._combo_diff_src.currentData() == self.SRC_FILE:
            self._combo_diff_src.setCurrentIndex(0)

    def _resolve_meta(self, seq: dict) -> tuple:
        """Wendet Quellen-Modus auf eine Sequenz an. Returns (seq_type, difficulty)."""
        bulk_type = self._combo_type.currentText().strip()
        bulk_diff = self._combo_difficulty.currentText().strip()
        if self._combo_type_src.currentData() == self.SRC_FILE:
            seq_type = seq.get("seq_type", "") or bulk_type
        else:
            seq_type = bulk_type
        if self._combo_diff_src.currentData() == self.SRC_FILE:
            difficulty = seq.get("difficulty", "") or bulk_diff
        else:
            difficulty = bulk_diff
        return seq_type, difficulty

    def _cased_calls(self, seq: dict) -> list:
        """Call-Liste einer Sequenz mit angewandtem Gross-/Kleinschreibungs-Modus."""
        mode = self._combo_case.currentData()
        if mode == seq_import.CASE_ASIS:
            return list(seq["calls"])
        return [seq_import.apply_case(c, mode) for c in seq["calls"]]

    # ---- Vorschau + Status ----

    def _build_dupe_set(self) -> set:
        """Liest alle existierenden calls_json fuer O(1)-Dubletten-Check.

        Ueber die volle Callliste (calls_json) statt der 15 Mirror-Felder, damit
        >15-Call-Sequenzen nicht faelschlich als Dublette gelten (BL calls_json)."""
        try:
            return self.db.get_all_calls_json()
        except Exception as e:
            print(f"[SeqImport] Dubletten-Cache fehlgeschlagen: {e}")
            return set()

    @staticmethod
    def _fields_tuple(calls: list):
        """Dubletten-Schluessel = kanonisches calls_json (volle Liste, kein 15-Cap)."""
        return calls_to_json(calls)

    def _count_duplicates(self) -> int:
        if not self._chk_dedup.isChecked() or not self._parsed:
            return 0
        existing = self._build_dupe_set()
        if not existing:
            return 0
        seen = set(existing)
        dupes = 0
        for seq in self._parsed:
            key = self._fields_tuple(self._cased_calls(seq))
            if key in seen:
                dupes += 1
            else:
                seen.add(key)
        return dupes

    def _update_preview(self, *_args):
        if not self._parsed:
            self._preview.setPlainText("")
            self._status_label.setText(_t("seq_import_status_empty"))
            return

        parts = []
        for i, seq in enumerate(self._parsed[:self.PREVIEW_BLOCKS], start=1):
            seq_type, difficulty = self._resolve_meta(seq)
            meta_bits = []
            if seq_type:
                meta_bits.append(seq_type)
            if difficulty:
                meta_bits.append(difficulty)
            if seq.get("level"):
                meta_bits.append(seq["level"])
            meta = " · ".join(meta_bits) if meta_bits else "—"
            parts.append(f"<b>#{i}</b>  <i>{meta}</i>")
            for c in self._cased_calls(seq):
                esc = (c.replace('&', '&amp;')
                        .replace('<', '&lt;').replace('>', '&gt;'))
                parts.append(f"&nbsp;&nbsp;{esc}")
            parts.append("")
        if len(self._parsed) > self.PREVIEW_BLOCKS:
            parts.append(f"<i>… +{len(self._parsed) - self.PREVIEW_BLOCKS}</i>")
        self._preview.setHtml("<br>".join(parts))

        # Status: erkannt / davon Duplikate
        total = len(self._parsed)
        dupes = self._count_duplicates()
        if dupes > 0:
            status = _t("seq_import_status_with_dupes",
                        total=total, new=total - dupes, dupes=dupes)
        else:
            status = _t("seq_import_status_total", total=total)
        self._status_label.setText(status)

    def _update_button_state(self, *_args):
        if not self._parsed:
            self._btn_import.setEnabled(False)
            return
        # Typ muss vorhanden sein — entweder per Bulk oder pro Sequenz
        if self._combo_type_src.currentData() == self.SRC_BULK:
            has_type = bool(self._combo_type.currentText().strip())
        else:
            # File-Mode: pro Sequenz oder Fallback Bulk
            fallback = self._combo_type.currentText().strip()
            has_type = all((s.get("seq_type") or fallback)
                           for s in self._parsed)
        self._btn_import.setEnabled(has_type)

    # ---- Import ----

    def _on_import(self):
        if not self._parsed:
            return
        # Meta pro Sequenz aufloesen, dann per Bulk-Import (schnell, eine
        # Transaktion, Index/Cache einmal) einspielen. Dedup gegen Bestand nur,
        # wenn die Checkbox gesetzt ist (calls_json-Schluessel).
        dedup = self._chk_dedup.isChecked()
        seqs = []
        for seq in self._parsed:
            calls = self._cased_calls(seq)
            if not calls:
                continue
            seq_type, difficulty = self._resolve_meta(seq)
            seqs.append({"calls": calls, "level": seq.get("level", ""),
                         "seq_type": seq_type, "difficulty": difficulty})

        QApplication.setOverrideCursor(Qt.WaitCursor)
        try:
            inserted, skipped = self.db.bulk_import_sequences(
                seqs, source="", dedup_against_existing=dedup)
        finally:
            QApplication.restoreOverrideCursor()

        self._inserted_count = inserted
        self._skipped_dupes = skipped
        self.accept()

    def get_summary(self) -> tuple:
        """Returns (inserted, skipped_dupes) — fuer den Aufrufer."""
        return self._inserted_count, self._skipped_dupes


class _CheckableSortItem(QListWidgetItem):
    """Sortiert angehakte Eintraege in einen Block oben (intern#74). Verwaiste
    Figuren (tier 0) bleiben IMMER ueber den regulaeren (tier 1) — unabhaengig
    vom Haken, wie bisher."""
    TIER_UNKNOWN = 0
    TIER_REGULAR = 1

    def __init__(self, text, tier, orig_index):
        super().__init__(text)
        self._tier = tier
        self._orig_index = orig_index

    def __lt__(self, other):
        return (self._tier, self.checkState() != Qt.Checked, self._orig_index) < \
               (other._tier, other.checkState() != Qt.Checked, other._orig_index)


def picker_entities_from_to_calls(to_calls):
    """Baut die deduplizierte Figuren-Liste fuer den CallFiguresPickerDialog.

    intern#87: teaching_order_calls ist eine View mit einer Zeile je
    (entity_id x Programm). Eine entity_id steht damit je Band einmal drin
    (Recycle in Mainstream UND Mainstream 2026). Fuers Mapping zaehlt nur die
    entity_id, nicht das Band -> pro entity_id EIN Eintrag, Label ohne
    [Programm]-Suffix. to_calls ist aufsteigend nach teaching_order, das erste
    Vorkommen ist das niedrigste Band. Programm-Separatoren ("-- Basic 1 --")
    sind keine Figuren und fliegen aus der Liste.

    Beide Picker-Einstiege (Call-Mapping-Dialog und Sequenz-Editor) rufen dies,
    damit die Dedup-Regel nur einmal im Code steht.

    Returns: (entity_list, eid_to_label, eid_min_to)
      entity_list : [(label, entity_id), ...] ohne Separatoren, fuer den Picker
      eid_to_label: {entity_id: label} inkl. Separatoren
      eid_min_to  : {entity_id: teaching_order} des niedrigsten Bandes
    """
    entity_list = []
    eid_to_label = {}
    eid_min_to = {}
    for eid, cname, to, _prog in to_calls:
        if eid in eid_to_label:
            continue   # entity_id schon gesehen (weiteres Band) -> ueberspringen
        eid_to_label[eid] = cname
        eid_min_to[eid] = to   # to_calls aufsteigend sortiert -> niedrigstes Band
        if not cname.startswith("--"):
            entity_list.append((cname, eid))
    return entity_list, eid_to_label, eid_min_to


class CallFiguresPickerDialog(QDialog):
    """Mehrfach-Picker: Figuren-Menge eines Call-Texts per Haken-Liste (BL-210.4).

    Eigenstaendig (keine DB, keine Interna anderer Dialoge), damit ihn auch der
    Sequenz-Editor nutzen kann. Ein Haken plus OK ist der Einzelfall, kein
    Haken plus OK die leere Menge (= Zuordnung entfernen).

    Args:
        entities: [(label, entity_id), ...] — nur echte Figuren
        selected: vorab angehakte entity_ids; ids ohne Eintrag in entities
            erscheinen ganz oben als eigener Haken "[entity_id]"
        allow_split: zeigt "An Komma aufteilen" (nur Call-Mapping-Dialog)
        unknown_ids: ids ohne calls-Zeile (SongDatabase.unknown_figures); ihr
            Haken zeigt "(unbekannt)", beim Speichern fallen sie weg
    """

    def __init__(self, entities, selected=(), parent=None, allow_split=False,
                 unknown_ids=()):
        super().__init__(parent)
        self.setWindowTitle(_t("seq_map_picker_title"))
        self.setMinimumSize(440, 520)
        layout = QVBoxLayout(self)

        self._search = QLineEdit()
        self._search.setPlaceholderText(_t("call_mapping_search_target"))
        self._search.setClearButtonEnabled(True)
        self._search.textChanged.connect(self._apply_filter)
        layout.addWidget(self._search)

        entities = list(entities)
        chosen = set(selected or ())
        # Zugeordnete Figuren ausserhalb der Liste (z.B. ohne call_programs-
        # Zeile) als eigene Haken fuehren: sonst loeschte schon ein OK ohne
        # Aenderung sie stillschweigend. Abhaken bleibt moeglich.
        known = {eid for _label, eid in entities}
        unknown_ids = set(unknown_ids)
        unknown = [(f"[{eid}] ({_t('call_mapping_picker_unknown')})"
                    if eid in unknown_ids else f"[{eid}]", eid)
                   for eid in dict.fromkeys(selected or ()) if eid not in known]
        # entity_id -> Eintraege in Listen-Reihenfolge. Haken und Anzeige laufen
        # darueber statt ueber alle ~760 Eintraege (Main-Thread, je Klick).
        self._items_by_eid = {}
        self._list = QListWidget()
        self._list.setUpdatesEnabled(False)
        combined = unknown + entities
        n_unknown = len(unknown)
        for idx, (label, eid) in enumerate(combined):
            tier = (_CheckableSortItem.TIER_UNKNOWN if idx < n_unknown
                    else _CheckableSortItem.TIER_REGULAR)
            item = _CheckableSortItem(label, tier, idx)
            item.setData(Qt.UserRole, eid)
            item.setFlags(item.flags() | Qt.ItemIsUserCheckable)
            item.setCheckState(Qt.Checked if eid in chosen else Qt.Unchecked)
            self._list.addItem(item)
            self._items_by_eid.setdefault(eid, []).append(item)
        self._resort()
        self._checked = chosen & self._items_by_eid.keys()
        # Erst nach dem Befuellen verbinden: das Vorab-Anhaken loest nichts aus
        self._list.itemChanged.connect(self._on_item_changed)
        layout.addWidget(self._list, 1)

        # Die Menge bleibt sichtbar, auch wenn der Suchfilter Haken ausblendet
        self._lbl_selected = QLabel()
        self._lbl_selected.setWordWrap(True)
        self._lbl_selected.setStyleSheet("font-size: 11px; color: #888;")
        layout.addWidget(self._lbl_selected)
        self._update_selected_label()
        self._search.setFocus()

        self._split = False
        btn_row = QHBoxLayout()
        if allow_split:
            # Davids Split-Weg: statt einer Menge den Call-Text beim Speichern
            # am Komma aufteilen (split_sequence_call_at_comma)
            btn_split = QPushButton(_t("call_mapping_split"))
            btn_split.setAutoDefault(False)
            btn_split.clicked.connect(self._on_split)
            btn_row.addWidget(btn_split)
        btn_row.addStretch()
        btn_ok = QPushButton(_t("btn_ok"))
        btn_ok.setDefault(True)
        btn_ok.clicked.connect(self.accept)
        btn_row.addWidget(btn_ok)
        btn_cancel = QPushButton(_t("btn_cancel"))
        btn_cancel.setAutoDefault(False)
        btn_cancel.clicked.connect(self.reject)
        btn_row.addWidget(btn_cancel)
        layout.addLayout(btn_row)

    def _items(self):
        return (self._list.item(i) for i in range(self._list.count()))

    def _on_split(self):
        self._split = True
        self.accept()

    def _resort(self, scroll_to=None):
        """Sortiert den Haken-Block neu (intern#74). scroll_to: Item, zu dem
        danach gescrollt wird — haelt den zuletzt geklickten Eintrag sichtbar,
        auch wenn er ins obere Drittel der Liste springt."""
        self._list.setUpdatesEnabled(False)
        self._list.sortItems()
        self._list.setUpdatesEnabled(True)
        if scroll_to is not None:
            self._list.scrollToItem(scroll_to)

    def _on_item_changed(self, item):
        """Die Referenz fuehrt eine Figur je Programm (z.B. Plus und Plus (2026))
        -> alle Eintraege derselben entity_id gleich anhaken. Das Umsortieren
        (intern#74) laeuft ueber QTimer.singleShot deferred statt synchron hier:
        sortItems() ueber bis zu ~760 Eintraege kann laut Messwerten auf
        langsamerer Hardware >5ms kosten — auf dem Main-Thread synchron im
        Klick-Handler waere das ein Verstoss gegen die Audio-Prioritaet-Regel
        (CLAUDE.md, TIC-0025). Der Haken selbst wird weiterhin sofort sichtbar,
        nur die Positions-Aenderung im naechsten Event-Loop-Tick."""
        eid, state = item.data(Qt.UserRole), item.checkState()
        if state == Qt.Checked:
            self._checked.add(eid)
        else:
            self._checked.discard(eid)
        self._list.blockSignals(True)
        for it in self._items_by_eid[eid]:
            if it.checkState() != state:
                it.setCheckState(state)
        self._list.blockSignals(False)
        QTimer.singleShot(0, self, lambda: self._resort(scroll_to=item))
        self._update_selected_label()

    def _update_selected_label(self):
        labels = [its[0].text() for eid, its in self._items_by_eid.items()
                  if eid in self._checked]
        self._lbl_selected.setText(
            _t("call_mapping_picker_selected", names=" | ".join(labels))
            if labels else _t("call_mapping_none"))

    def _apply_filter(self, text):
        """Blendet Eintraege ohne Teiltreffer aus (case-insensitive). Haken
        ausgeblendeter Eintraege bleiben stehen und zaehlen weiter."""
        needle = text.strip().lower()
        self._list.setUpdatesEnabled(False)
        for it in self._items():
            it.setHidden(bool(needle) and needle not in it.text().lower())
        self._list.setUpdatesEnabled(True)

    def set_search_text(self, text: str):
        """Setzt das Suchfeld; filtert wie beim Tippen."""
        self._search.setText(text)

    def visible_entity_ids(self) -> list:
        """entity_ids der nach dem Suchfilter sichtbaren Eintraege."""
        return list(dict.fromkeys(
            it.data(Qt.UserRole) for it in self._items() if not it.isHidden()))

    def selected_entity_ids(self) -> list:
        """Angehakte entity_ids in urspruenglicher Listen-/Teaching-Reihenfolge —
        bewusst NICHT die aktuelle (dynamisch sortierte) Sichtbar-Reihenfolge.
        SequencesWidget._handle_line_dblclick verlaesst sich beim Speichern
        direkt auf diese stabile Rangfolge (hoechste Teaching-Order zuerst).
        CallMappingDialog dagegen sortiert das Ergebnis selbst per
        _rank_figures() neu."""
        return [eid for eid in self._items_by_eid if eid in self._checked]

    def split_requested(self) -> bool:
        """True, wenn "An Komma aufteilen" gewaehlt wurde (statt einer Menge)."""
        return self._split


class _NumericItem(QTableWidgetItem):
    """QTableWidgetItem mit numerischer Sortierung (fuer Anzahl-Spalte)."""

    def __lt__(self, other):
        try:
            return (self.data(Qt.DisplayRole) or 0) < (other.data(Qt.DisplayRole) or 0)
        except TypeError:
            return super().__lt__(other)


class CallMappingOptimizeDialog(QDialog):
    """Rueckfrage zum Knopf "Optimieren" im Call-Mapping-Dialog (intern#97).

    Zeigt die drei Gruppen (neu zuordnen / ergaenzen / aendern) mit ihrer
    Anzahl, jede mit eigenem Haken (vorbelegt). counts: {Gruppe: Anzahl} mit
    den Gruppen "new", "extend", "change". chosen_groups() liefert die
    angehakten Gruppen als Menge.
    """

    GROUPS = ("new", "extend", "change")

    def __init__(self, counts: dict, parent=None):
        super().__init__(parent)
        self.setWindowTitle(_t("call_mapping_optimize_title"))
        layout = QVBoxLayout(self)
        layout.addWidget(QLabel(_t("call_mapping_optimize_intro")))
        self._checks = {}
        for key in self.GROUPS:
            count = counts.get(key, 0)
            cb = QCheckBox(_t(f"call_mapping_optimize_{key}", count=count))
            cb.setChecked(count > 0)
            cb.setEnabled(count > 0)
            layout.addWidget(cb)
            self._checks[key] = cb
        buttons = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)

    def chosen_groups(self) -> set:
        return {k for k, cb in self._checks.items() if cb.isChecked()}


class CallMappingDialog(QDialog):
    """Dialog zum Verwalten des Call-Text-Mappings.

    Zeigt alle Call-Texte aus den Sequenzen mit Haeufigkeit und aktuellem Mapping.
    Filter-Toggle: Nicht gemappt / Gemappt / Alle / Vorschlag weicht ab.
    Tabelle ist nach allen Spalten sortierbar.
    Auto-Vorschlag: normalisierter Textvergleich (Prefixe/Suffixe abschneiden).
    Mengen-Vorschlag (BL-210.8): suggest_figure_set() erkennt Call-Texte mit
    mehreren Figuren (All-8/Anything/Split) und schlaegt die Menge gelb vor,
    mit Vorrang vor dem Einzel-Fuzzy-Vorschlag.
    """

    # Filter-Werte
    _F_UNMAPPED = "unmapped"
    _F_MAPPED   = "mapped"
    _F_ALL      = "all"
    _F_MISMATCH = "mismatch"
    _F_FOCUS    = "focus"   # intern#119: nur die Call-Texte einer Sequenz

    # Rollenwert der Figur-Spalte fuer "An Komma aufteilen"
    _SPLIT = "__SPLIT_COMMA__"

    def __init__(self, db, parent=None, focus_texts=None):
        """focus_texts: Call-Texte, auf die der Dialog beim Oeffnen gefiltert
        wird (intern#119, Rechtsklick auf eine rote Sequenz). Der Filter bleibt
        als eigener Eintrag waehlbar; None = normaler Start."""
        super().__init__(parent)
        self.db = db
        self._focus_texts = set(focus_texts) if focus_texts else None
        self._all_data    = []   # [(call_text, count, eid, mapped_by), ...]
        self._entity_list = []   # [(label, entity_id), ...] — Figuren fuer den Picker
        self._eid_to_label = {}
        self._eid_min_to   = {}  # entity_id -> frueheste Teaching-Order (Rangfolge)
        self._figure_sets  = {}  # call_text -> [entity_id, ...], hoechste zuerst
        self._set_cache    = {}  # call_text -> [entity_id, ...], BL-210.8
        self._set_cache_ms = 0.0
        self._matcher      = None  # CallMatcher, wird in _prepare_data() gesetzt
        self._alive        = True   # False sobald der Dialog schliesst
        self._pending_texts = []    # noch zu berechnende Vorschlaege (chunked)
        self._pending_pos   = 0
        self._wrote_assignments = False  # intern#97: "Optimieren" hat geschrieben
        self._split_done = False         # intern#278: Speichern hat Call-Texte geteilt
        self.setWindowTitle(_t("call_mapping_title"))
        self.setMinimumSize(900, 600)
        self._build_ui()
        # Matcher-Aufbau + ~11k Zeilen laden dauern 1-3 s. Nicht synchron in
        # __init__, sonst haengt die App, bevor das Fenster ueberhaupt erscheint.
        # Stattdessen: Fenster sofort mit Ladehinweis zeigen, dann laden.
        self._loaded_once = False
        self._label_info.setText(_t("call_mapping_loading"))

    @property
    def wrote_assignments(self) -> bool:
        """True, sobald "Optimieren" Zuordnungen geschrieben hat -- dann muss
        der Aufrufer die Sequenzen auch bei Abbrechen neu mappen."""
        return self._wrote_assignments

    @property
    def split_done(self) -> bool:
        """intern#278: True, wenn Speichern einen Call-Text am Komma geteilt hat.
        Das aendert die Sequenzen selbst; dann rechnet der Aufrufer alle neu."""
        return self._split_done

    def showEvent(self, event):
        super().showEvent(event)
        # Beim ersten Anzeigen die schwere Arbeit anstossen — nach dem Paint,
        # damit Fenster + Ladehinweis zuerst sichtbar sind.
        if not self._loaded_once:
            self._loaded_once = True
            QTimer.singleShot(0, self, self._load_deferred)

    def _load_deferred(self):
        """Baut Matcher + Tabelle auf. Die teure Fuzzy-Vorschlags-Schleife (~2 s)
        laeuft NICHT hier, sondern danach im Hintergrund-Worker — das Fenster ist
        so sofort da; noch fehlende Vorschlaege faerben sich nach."""
        import time
        _t0 = time.perf_counter()
        # Zuerst das Fenstergeruest (Filter, Suchleiste, Buttons, leere Tabelle,
        # "Lädt…") malen lassen, BEVOR die ~600 ms Datenaufbau laufen. Sonst
        # bliebe das ganze Fenster bis dahin weiss. singleShot(0) kommt dem ersten
        # Paint zuvor -> hier explizit erzwingen.
        QApplication.processEvents()
        QApplication.setOverrideCursor(Qt.WaitCursor)
        try:
            self._prepare_data()
            _t1 = time.perf_counter()
            self._load_table()
            self._btn_optimize.setEnabled(True)
            if self._focus_texts and self._table.rowCount():
                # intern#119: gleich auf die erste Figur-Zelle -> Doppelklick/F2
                self._table.setCurrentCell(0, 2)
                self._table.scrollToItem(self._table.item(0, 2))
            _t2 = time.perf_counter()
        finally:
            QApplication.restoreOverrideCursor()
        # Sichtbaren Bereich sofort einfaerben, damit er nicht auf die Vorschlaege
        # wartet, und ERZWINGEN, dass Qt die Tabelle jetzt malt — bevor die
        # (CPU-lastige) Vorschlagsberechnung laeuft. Ohne dieses processEvents
        # blieb das Fenster weiss, bis alles fertig war.
        self._color_visible_rows_now()
        QApplication.processEvents()
        _t3 = time.perf_counter()
        print(f"[Call-Mapping] Open: prepare {(_t1-_t0)*1000:.0f}ms "
              f"(davon mengen {self._set_cache_ms:.0f}ms), "
              f"load_table {(_t2-_t1)*1000:.0f}ms, sichtbar-faerben {(_t3-_t2)*1000:.0f}ms, "
              f"gesamt {(_t3-_t0)*1000:.0f}ms ({self._table.rowCount()} Zeilen)")
        self._start_progressive_suggestions()

    def _start_progressive_suggestions(self):
        """Berechnet fehlende Vorschlaege in kleinen Haeppchen auf dem Main-Thread
        (statt in einem Thread, der den GIL haelt und das Malen blockiert). Nach
        jedem Haeppchen kehrt die Kontrolle zur Event-Loop zurueck -> Qt malt und
        bleibt bedienbar; die Farben laufen sichtbar von oben durch. Beim zweiten
        Oeffnen (Cache warm) faellt das ganz weg -> instant."""
        self._pending_texts = list(dict.fromkeys(
            r[0] for r in self._all_data
            if r[2] is None and r[0] not in self._suggest_cache))
        self._pending_pos = 0
        if not self._pending_texts:
            return
        self._label_info.setText(_t("call_mapping_computing"))
        QTimer.singleShot(0, self, self._process_suggest_chunk)

    def _process_suggest_chunk(self):
        """Ein Haeppchen (~20 ms) berechnen, sichtbare Zeilen faerben, dann per
        singleShot das naechste — die Event-Loop malt dazwischen."""
        if not self._alive:
            return
        CHUNK = 100   # ~100 Texte * ~0,2 ms ~ 20 ms pro Tick
        texts = self._pending_texts
        end = min(self._pending_pos + CHUNK, len(texts))
        for i in range(self._pending_pos, end):
            t = texts[i]
            if t not in self._suggest_cache:
                self._suggest_cache[t] = self._matcher.suggest(t)
        self._pending_pos = end
        # Was der Nutzer gerade sieht, sofort einfaerben.
        self._color_visible_rows_now()
        if end < len(texts):
            QTimer.singleShot(0, self, self._process_suggest_chunk)
        else:
            # Fertig: alle Zeilen faerben (auch die nie sichtbaren, fuer Sortierung/
            # Figur-Spaltensuche) und die Info-Zeile auf die Zaehlung zuruecksetzen.
            self._apply_cached_suggestions()
            self._apply_column_filters()

    def closeEvent(self, event):
        # Laufende Chunk-Verarbeitung stoppen (die Ticks pruefen self._alive).
        self._alive = False
        super().closeEvent(event)

    # ------------------------------------------------------------------ UI --

    def _build_ui(self):
        layout = QVBoxLayout(self)
        layout.setSpacing(6)

        # Filter-Zeile
        filter_row = QHBoxLayout()
        filter_row.addWidget(QLabel(_t("call_mapping_filter_label")))
        self._combo_filter = QComboBox()
        self._combo_filter.addItem(_t("call_mapping_f_unmapped"), self._F_UNMAPPED)
        self._combo_filter.addItem(_t("call_mapping_f_mapped"),   self._F_MAPPED)
        self._combo_filter.addItem(_t("call_mapping_f_all"),      self._F_ALL)
        self._combo_filter.addItem(_t("call_mapping_f_mismatch"), self._F_MISMATCH)
        if self._focus_texts:
            # Vor dem connect(): der Aufbau soll kein _load_table ausloesen.
            self._combo_filter.insertItem(
                0, _t("call_mapping_f_focus", count=len(self._focus_texts)),
                self._F_FOCUS)
            self._combo_filter.setCurrentIndex(0)
        self._combo_filter.currentIndexChanged.connect(self._load_table)
        filter_row.addWidget(self._combo_filter)
        filter_row.addStretch()
        self._label_info = QLabel()
        self._label_info.setStyleSheet("font-size: 11px; color: #888;")
        filter_row.addWidget(self._label_info)
        layout.addLayout(filter_row)

        hint = QLabel(_t("call_mapping_hint"))
        hint.setStyleSheet("font-size: 11px; color: #888;")
        hint.setWordWrap(True)
        layout.addWidget(hint)

        # Tabelle
        self._table = QTableWidget()
        self._table.setColumnCount(4)
        self._table.setHorizontalHeaderLabels([
            _t("call_mapping_col_raw"),
            _t("call_mapping_col_count"),
            _t("call_mapping_col_target"),
            _t("call_mapping_col_source"),
        ])
        self._table.setSelectionBehavior(QAbstractItemView.SelectRows)
        self._table.setSelectionMode(QAbstractItemView.ExtendedSelection)
        self._table.horizontalHeader().setSectionResizeMode(0, QHeaderView.Stretch)
        self._table.horizontalHeader().setSectionResizeMode(1, QHeaderView.ResizeToContents)
        self._table.horizontalHeader().setSectionResizeMode(2, QHeaderView.Stretch)
        self._table.horizontalHeader().setSectionResizeMode(3, QHeaderView.ResizeToContents)
        self._table.verticalHeader().setVisible(False)
        self._table.setSortingEnabled(True)
        # Keine Zelle direkt editierbar — einmal hier statt setFlags je Figur-Item
        self._table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        # Figur-Spalte: Doppelklick (oder F2) oeffnet den Mehrfach-Picker
        self._table.doubleClicked.connect(self._open_figures_picker)
        f2 = QShortcut(QKeySequence(Qt.Key_F2), self._table)
        f2.setContext(Qt.WidgetShortcut)
        f2.activated.connect(
            lambda: self._open_figures_picker(
                self._table.model().index(self._table.currentIndex().row(), 2)))

        # Rechtsklick auf die Call-Text-Spalte -> "Beispiel zeigen" (Sequenzen,
        # die diesen Text nutzen, in einem eigenen Betrachter durchblaettern).
        self._table.setContextMenuPolicy(Qt.CustomContextMenu)
        self._table.customContextMenuRequested.connect(self._on_table_context_menu)
        self._example_win = None   # lazy erzeugter Beispiel-Betrachter
        # Beim Scrollen die neu sichtbaren Zeilen sofort einfaerben (waehrend der
        # Worker noch rechnet). Nach dem Worker ein guenstiger No-Op.
        self._table.verticalScrollBar().valueChanged.connect(
            lambda *_: self._color_visible_rows_now())

        # --- Per-Spalten-Suchzeile (Filter je Textspalte) ---
        # Substring-Filter, case-insensitive; Breiten an die Spalten gekoppelt,
        # damit die Felder unter ihren Ueberschriften sitzen. Anzahl-Spalte ohne
        # Filter (numerisch). Zweck u.a.: Figuren nach Muster wie "& Spread" finden.
        self._col_filters = []
        search_bar = QHBoxLayout()
        search_bar.setSpacing(0)
        search_bar.setContentsMargins(self._table.frameWidth(), 0, 0, 0)
        _ph = {0: _t("call_mapping_search_raw"),
               2: _t("call_mapping_search_target"),
               3: _t("call_mapping_search_source")}
        for col in range(4):
            edit = QLineEdit()
            if col in _ph:
                edit.setPlaceholderText(_ph[col])
                edit.setClearButtonEnabled(True)
                edit.textChanged.connect(self._apply_column_filters)
            else:
                edit.setEnabled(False)   # Anzahl: kein Textfilter
            self._col_filters.append(edit)
            search_bar.addWidget(edit)
        layout.addLayout(search_bar)
        layout.addWidget(self._table)

        # Suchfeld-Breiten an die Spaltenbreiten koppeln
        self._table.horizontalHeader().sectionResized.connect(
            lambda *_: self._sync_filter_widths())
        QTimer.singleShot(0, self, self._sync_filter_widths)

        # Buttons
        btn_layout = QHBoxLayout()
        self._btn_confirm_sel = QPushButton(_t("call_mapping_confirm_selected"))
        self._btn_confirm_sel.clicked.connect(self._on_confirm_selected)
        btn_layout.addWidget(self._btn_confirm_sel)
        # intern#97: alle abweichenden Mengen-Vorschlaege auf einen Schlag
        self._btn_optimize = QPushButton(_t("call_mapping_optimize"))
        self._btn_optimize.setToolTip(_t("call_mapping_optimize_tip"))
        self._btn_optimize.clicked.connect(self._on_optimize)
        # Erst nach dem Laden bedienbar (_load_deferred) -- vorher gibt es
        # noch keine Mengen-Vorschlaege.
        self._btn_optimize.setEnabled(False)
        btn_layout.addWidget(self._btn_optimize)
        btn_layout.addStretch()
        self._btn_save = QPushButton(_t("call_mapping_save"))
        self._btn_save.setDefault(True)
        self._btn_save.clicked.connect(self._on_save)
        btn_layout.addWidget(self._btn_save)
        btn_cancel = QPushButton(_t("btn_cancel"))
        btn_cancel.clicked.connect(self.reject)
        btn_layout.addWidget(btn_cancel)
        layout.addLayout(btn_layout)

    # ---------------------------------------------------------- Daten laden --

    def _prepare_data(self):
        """Laedt alle Daten einmalig aus der DB (kein Rendering)."""
        self.db.ensure_filler_words_entity()
        self._all_data = self.db.get_all_call_texts_with_mapping()
        # BL-210.4: alle Figuren-Mengen in EINER Abfrage, keine DB-Abfrage je Zeile
        self._figure_sets = self.db.get_all_call_text_figures()

        to_calls = self.db.get_teaching_order_calls()

        # Picker-Liste nur mit echten Figuren, pro entity_id einmal, Label ohne
        # [Programm]-Suffix (intern#87). Dieselbe Dedup nutzt der Sequenz-Editor
        # -> gemeinsame Helferfunktion.
        (self._entity_list,
         self._eid_to_label,
         self._eid_min_to) = picker_entities_from_to_calls(to_calls)

        import time

        # BL-210.8: Mengen-Vorschlag (suggest_figure_set) einmalig je Call-Text.
        # Lookups wie im Sequenz-Editor ueber figure_set_lookups (BL-210.12).
        t0 = time.perf_counter()
        exact_lookup, rest_lookup = figure_set_lookups(to_calls, self._figure_sets)
        # call_text -> [entity_id, ...]; eigenes Dict, _suggest_cache bleibt
        # unberuehrt. Nur die Figurenliste; pattern liest niemand -- bei
        # Bedarf (Massen-Uebernahme, intern#81) ergaenzen.
        self._set_cache = {}
        for ct in dict.fromkeys(r[0] for r in self._all_data):
            figs = suggest_figure_set(ct, exact_lookup, rest_lookup)[0]
            if figs:
                self._set_cache[ct] = figs
        self._set_cache_ms = (time.perf_counter() - t0) * 1000

        # CallMatcher: Drei-Stufen-Matching (exakt → Token-Overlap → SequenceMatcher)
        self._matcher = _CallMatcher(to_calls)
        # Fuzzy-Vorschlag je Call-Text, sitzungsweit gecacht.
        # Key = call_text -> (score, entity_id).
        self._suggest_cache = fuzzy_suggest_cache(to_calls)

    def _load_table(self):
        """Befuellt die Tabelle gemaess aktivem Filter — alle Zeilen auf einmal."""
        fval = self._combo_filter.currentData()
        if fval == self._F_UNMAPPED:
            rows = [r for r in self._all_data if r[2] is None]
        elif fval == self._F_MAPPED:
            rows = [r for r in self._all_data if r[2] is not None]
        elif fval == self._F_MISMATCH:
            rows = [r for r in self._all_data if self._suggestion_differs(r[0])]
        elif fval == self._F_FOCUS:
            rows = [r for r in self._all_data if r[0] in self._focus_texts]
        else:
            rows = self._all_data

        self._label_info.setText(
            _t("call_mapping_info", count=len(rows))
        )

        self._table.setSortingEnabled(False)
        self._table.setUpdatesEnabled(False)
        self._table.setRowCount(0)
        self._table.setRowCount(len(rows))
        none_label = _t("call_mapping_none")   # einmal statt je Zeile
        # Spalte "Quelle" uebersetzt (intern#88); der interne Wert bleibt
        # englisch und steht in _all_data, die Anzeige wird nie zurueckgelesen.
        source_labels = {mb: _t(f"call_mapping_source_{mb}")
                         for mb in ("auto", "manual", "inferred")}

        for i, (call_text, count, entity_id, mapped_by) in enumerate(rows):

            # Col 0: Call-Text — Hintergrundfarbe je nach Match-Qualitaet
            item0 = QTableWidgetItem(call_text)
            item0.setData(Qt.UserRole, call_text)
            item0.setFlags(item0.flags() & ~Qt.ItemIsEditable)
            self._table.setItem(i, 0, item0)

            # Col 1: Anzahl (numerisch sortierbar)
            item1 = _NumericItem()
            item1.setData(Qt.DisplayRole, count)
            item1.setTextAlignment(Qt.AlignCenter)
            item1.setFlags(item1.flags() & ~Qt.ItemIsEditable)
            self._table.setItem(i, 1, item1)

            # Col 2: Figuren-Menge (Doppelklick oeffnet den Picker). Rollenwert
            # und Anzeige fuer den Normalfall (eine Figur) direkt, ohne Helfer-
            # Aufrufe je Zeile — ~13k Zeilen auf dem Main-Thread.
            if entity_id:
                # Bereits gemappt — gruen
                figures = self._figure_sets.get(call_text)
                if figures and len(figures) > 1:
                    stored = list(figures)
                    label = self._figures_text(figures)
                else:
                    stored = entity_id
                    label = self._eid_to_label.get(entity_id) or f"[{entity_id}]"
                item0.setBackground(QColor("#d4edda"))
            else:
                # Mengen-Vorschlag (suggest_figure_set) hat Vorrang vor dem
                # Fuzzy-Einzel-Vorschlag — gelb wie ein unsicherer Fuzzy-Treffer.
                sug = self._set_cache.get(call_text)
                if sug is not None:
                    figures = self._rank_figures(sug)
                    stored = self._stored(figures)
                    label = self._figures_text(figures)
                    item0.setBackground(self._bg_for_score(_CallMatcher.UNCERTAIN))   # gelb
                elif (cached := self._suggest_cache.get(call_text)) is not None:
                    # Auto-Vorschlag via CallMatcher — aus dem Cache. Ist er noch nicht
                    # berechnet (erster Aufbau, Worker laeuft noch), bleibt die Zeile
                    # neutral-hellgrau und wird von _apply_cached_suggestions nachgefaerbt.
                    score, suggested = cached
                    stored = suggested
                    label = self._eid_to_label.get(suggested, none_label)
                    item0.setBackground(self._bg_for_score(score))
                else:
                    stored = None
                    label = none_label
                    # Helles Grau (nicht Theme-Default): der erzwungene dunkle Text
                    # muss auch im Dark-Theme lesbar bleiben.
                    item0.setBackground(QColor("#e9ecef"))
            # Immer dunkle Schrift auf den hellen Pastell-Hintergruenden — sonst
            # ist der Call-Text im Dark-Theme (heller Standard-Text) unlesbar.
            # Gilt themeunabhaengig, weil die Hintergruende fix hell sind.
            item0.setForeground(QColor("#212529"))
            item2 = QTableWidgetItem(label)
            item2.setData(Qt.UserRole,     stored)   # aktuell (Picker aktualisiert)
            item2.setData(Qt.UserRole + 1, stored)   # original (fuer Change-Detection)
            self._table.setItem(i, 2, item2)

            # Col 3: Quelle
            source = source_labels.get(mapped_by, mapped_by) if mapped_by else "—"
            item3 = QTableWidgetItem(source)
            item3.setFlags(item3.flags() & ~Qt.ItemIsEditable)
            self._table.setItem(i, 3, item3)

        self._table.setUpdatesEnabled(True)
        self._table.setSortingEnabled(True)
        # Aktive Spalten-Suchfilter nach dem Neuladen erneut anwenden
        self._apply_column_filters()

    @staticmethod
    def _bg_for_score(score):
        """Zeilen-Hintergrund nach Vorschlags-Qualitaet (fix helle Farben)."""
        if score >= _CallMatcher.CONFIDENT:
            return QColor("#d4edda")   # gruen: sicherer Vorschlag
        if score >= _CallMatcher.UNCERTAIN:
            return QColor("#fff3cd")   # gelb: unsicherer Vorschlag
        return QColor("#f8d7da")       # rot: kein Vorschlag

    def _apply_row_suggestion(self, row):
        """Faerbt EINE Zeile anhand des Caches ein und setzt den Vorschlag.
        Zeilen, die beim Laden schon gemappt waren, bleiben unberuehrt."""
        item0 = self._table.item(row, 0)
        item2 = self._table.item(row, 2)
        if not item0 or not item2:
            return
        if self._figures(item2, Qt.UserRole + 1):
            return   # beim Laden gemappt oder mit Mengen-Vorschlag belegt
        # Absicherung fuer Mengen-Vorschlaege: im heutigen synchronen Ablauf
        # durch die Pruefung oben bereits abgedeckt (UserRole+1 ist dann
        # schon belegt) und darum hier nicht erreichbar.
        if item0.data(Qt.UserRole) in self._set_cache:
            return
        cached = self._suggest_cache.get(item0.data(Qt.UserRole))
        if cached is None:
            return
        score, suggested = cached
        if not self._figures(item2, Qt.UserRole):
            # Nutzer hat noch nichts gewaehlt -> Vorschlag uebernehmen. Original
            # (UserRole+1) = Vorschlag: so gilt der Auto-Vorschlag wie bisher
            # NICHT als Aenderung beim "Speichern" (nur "Bestaetigen" schreibt ihn).
            figures = [suggested] if suggested else []
            item2.setData(Qt.UserRole + 1, self._stored(figures))
            self._show_figures(item2, figures)
            item0.setBackground(self._bg_for_score(score))
        else:
            # Nutzer hat schon selbst gewaehlt -> Auswahl behalten, gruen faerben.
            item0.setBackground(QColor("#d4edda"))

    def _apply_cached_suggestions(self):
        """Faerbt alle noch neutralen (Worker-)Zeilen anhand des Caches nach."""
        self._table.setUpdatesEnabled(False)
        for row in range(self._table.rowCount()):
            self._apply_row_suggestion(row)
        self._table.setUpdatesEnabled(True)

    def _color_visible_rows_now(self):
        """Faerbt die aktuell SICHTBAREN Zeilen sofort ein (synchron, ~40 Zeilen
        = wenige ms), damit der sichtbare Bereich beim Oeffnen nicht erst auf den
        Hintergrund-Worker warten muss. Der Rest wird vom Worker nachgezogen."""
        if getattr(self, "_matcher", None) is None:
            return   # noch nicht vorbereitet (frueher Scroll-Event)
        tbl = self._table
        n = tbl.rowCount()
        if n == 0:
            return
        h = tbl.viewport().height()
        top = tbl.rowAt(0)
        if top < 0:
            top = 0
        bottom = tbl.rowAt(max(0, h - 1))
        if bottom < 0:
            bottom = n - 1
        rows = range(max(0, top), min(n, bottom + 2))
        # Fehlende Vorschlaege dieser Zeilen berechnen (in den geteilten Cache) ...
        for row in rows:
            it0 = tbl.item(row, 0)
            it2 = tbl.item(row, 2)
            if it0 and it2 and not self._figures(it2, Qt.UserRole + 1):
                ct = it0.data(Qt.UserRole)
                if ct not in self._suggest_cache:
                    self._suggest_cache[ct] = self._matcher.suggest(ct)
        # ... und anwenden.
        tbl.setUpdatesEnabled(False)
        for row in rows:
            self._apply_row_suggestion(row)
        tbl.setUpdatesEnabled(True)

    def _sync_filter_widths(self):
        """Koppelt die Breite der Suchfelder an die jeweiligen Spaltenbreiten."""
        header = self._table.horizontalHeader()
        for col, edit in enumerate(self._col_filters):
            edit.setFixedWidth(max(0, header.sectionSize(col)))

    def _apply_column_filters(self):
        """Blendet Zeilen aus, die nicht ALLE aktiven Spalten-Suchbegriffe
        enthalten (Substring, case-insensitive)."""
        active = []
        for col, edit in enumerate(self._col_filters):
            if edit.isEnabled():
                txt = edit.text().strip().lower()
                if txt:
                    active.append((col, txt))
        visible = 0
        for row in range(self._table.rowCount()):
            show = True
            for col, txt in active:
                item = self._table.item(row, col)
                if txt not in (item.text().lower() if item else ""):
                    show = False
                    break
            self._table.setRowHidden(row, not show)
            if show:
                visible += 1
        # Info-Zeile: bei aktivem Suchfilter sichtbare Anzahl zeigen
        if active:
            self._label_info.setText(
                _t("call_mapping_info_filtered",
                   visible=visible, total=self._table.rowCount()))
        else:
            self._label_info.setText(
                _t("call_mapping_info", count=self._table.rowCount()))

    # ---------------------------------------------------- Figuren-Mengen --
    # Rollen der Figur-Spalte (Spalte 2):
    #   Qt.UserRole     aktuelle Menge (Picker schreibt)
    #   Qt.UserRole + 1 Menge beim Laden bzw. Auto-Vorschlag (Change-Detection)
    # Rollenwert: None fuer die leere Menge; ein String fuer genau eine Figur
    # (Normalfall, wie vor BL-210 — billiger als eine Liste je Zeile) und fuer
    # den Split-Marker _SPLIT; eine Liste [entity_id, ...] (hoechste zuerst)
    # erst ab zwei Figuren. Gelesen wird immer ueber _figures(): PySide6 gibt
    # Sequenzen als Liste zurueck, und eine leere Liste ist nicht None.

    @staticmethod
    def _stored(figures):
        """Menge -> Rollenwert."""
        if not figures:
            return None
        if len(figures) == 1:
            return figures[0]   # Einzel-Figur oder Split-Marker
        return list(figures)

    @staticmethod
    def _figures(item, role) -> tuple:
        """Rollenwert -> Menge als Tupel: () = keine Zuordnung, (_SPLIT,) = Split."""
        value = item.data(role)
        if not value:
            return ()
        if isinstance(value, str):
            return (value,)
        return tuple(value)

    def _figures_text(self, figures) -> str:
        """Anzeige: alle Figuren mit Trenner, ab zwei Figuren vorn "+n"."""
        if not figures:
            return _t("call_mapping_none")
        if len(figures) == 1:   # Normalfall ohne join (_load_table: ~13k Zeilen)
            eid = figures[0]
            if eid == self._SPLIT:
                return _t("call_mapping_split")
            return self._eid_to_label.get(eid) or f"[{eid}]"
        labels = " | ".join(self._eid_to_label.get(e) or f"[{e}]" for e in figures)
        return f"+{len(figures) - 1}  {labels}"

    def _rank_figures(self, entity_ids) -> list:
        """Hoechste Figur zuerst, mit demselben Schluessel wie die DB."""
        key = SongDatabase._figure_rank_key
        return sorted(dict.fromkeys(entity_ids),
                      key=lambda eid: key(eid, self._eid_min_to.get(eid)))

    def _show_figures(self, item2, figures):
        """Setzt aktuelle Menge und Anzeige einer Figur-Zelle. Die Anzeige
        zuletzt: bei aktiver Sortierung kann die Zeile danach wandern."""
        item2.setData(Qt.UserRole, self._stored(figures))
        item2.setData(Qt.DisplayRole, self._figures_text(figures))

    def _open_figures_picker(self, index):
        """Doppelklick/F2 auf die Figur-Spalte: Mehrfach-Picker (BL-210.4)."""
        if not index.isValid() or index.column() != 2:
            return
        item0 = self._table.item(index.row(), 0)
        item2 = self._table.item(index.row(), 2)
        if item0 is None or item2 is None:
            return
        current = self._figures(item2, Qt.UserRole)
        if current == (self._SPLIT,):
            current = ()
        sug = self._set_cache.get(item0.data(Qt.UserRole))
        if sug and set(current) == set(self._figures(item2, Qt.UserRole + 1)):
            current = tuple(sug)   # Nutzer hat noch nichts gewaehlt -> Vorschlag anhaken
        with owned_dialog(CallFiguresPickerDialog(self._entity_list, selected=current,
                                                  parent=self, allow_split=True,
                                                  unknown_ids=self.db.unknown_figures(current))) as dlg:
            dlg.setWindowTitle(_t("seq_map_picker_text", text=item0.data(Qt.UserRole)))
            if dlg.exec() != QDialog.Accepted:
                return
            # Ueber das gemerkte Item schreiben, nicht ueber den Zeilenindex: waehrend
            # der Picker offen war, kann die Vorschlags-Einfaerbung umsortiert haben.
            if dlg.split_requested():
                self._show_figures(item2, [self._SPLIT])
            else:
                self._show_figures(item2, self._rank_figures(dlg.selected_entity_ids()))

    # ----------------------------------------------------- Beispiel zeigen --

    def _on_table_context_menu(self, pos):
        """Rechtsklick-Menue auf der Call-Text-Spalte: "Beispiel zeigen"."""
        index = self._table.indexAt(pos)
        if not index.isValid() or index.column() != 0:
            return
        item0 = self._table.item(index.row(), 0)
        if item0 is None:
            return
        call_text = item0.data(Qt.UserRole)
        if not call_text:
            return
        menu = QMenu(self)
        act = menu.addAction(_t("call_mapping_show_example"))
        chosen = menu.exec(self._table.viewport().mapToGlobal(pos))
        if chosen is act:
            self._show_call_examples(call_text)

    def _show_call_examples(self, call_text: str):
        """Oeffnet einen nicht-modalen Betrachter mit allen Sequenzen, die diesen
        Call-Text nutzen — zum Durchblaettern, der Treffer ist hervorgehoben.

        Bewusst ein EIGENES Fenster (eigene SequenceViewWidget-Instanz) statt des
        Docks im Hauptfenster: der Mapping-Dialog ist modal, der Dock waere
        gesperrt. Als Kind des modalen Dialogs bleibt dieses Fenster bedienbar.
        """
        seq_ids = self.db.get_sequence_ids_with_call_text(call_text)
        if not seq_ids:
            QMessageBox.information(
                self, _t("call_mapping_show_example"),
                _t("call_mapping_example_none", text=call_text))
            return

        win = self._example_win
        if win is None:
            win = QDialog(self)
            win.setModal(False)
            win.setMinimumSize(420, 480)
            vbox = QVBoxLayout(win)
            vbox.setContentsMargins(8, 8, 8, 8)
            lbl = QLabel()
            lbl.setWordWrap(True)
            lbl.setStyleSheet("font-weight: bold;")
            vbox.addWidget(lbl)
            skin_mgr = getattr(self.parent(), "skin_mgr", None)
            viewer = SequenceViewWidget(self.db, skin_mgr=skin_mgr)
            # Reiner Betrachter: Bearbeiten/Loeschen/Notizen ausblenden.
            for btn in ("_btn_edit", "_btn_delete", "_btn_to_notes"):
                b = getattr(viewer, btn, None)
                if b is not None:
                    b.hide()
            vbox.addWidget(viewer, 1)
            win._lbl = lbl
            win._viewer = viewer
            self._example_win = win

        win.setWindowTitle(_t("call_mapping_example_title", text=call_text))
        win._lbl.setText(_t("call_mapping_example_header",
                            text=call_text, count=len(seq_ids)))
        win._viewer._highlight_text = call_text
        win._viewer.set_sequence(self.db, seq_ids, 0)
        win.show()
        win.raise_()
        win.activateWindow()

    # ------------------------------------------------------------ Speichern --

    def _patch_written(self, written: dict, mapped_by: str):
        """Zieht frisch geschriebene Zuordnungen im In-Memory-Modell nach, statt
        alles neu aus der DB zu lesen. written: {call_text: [Figuren, hoechste
        zuerst]}; in _all_data (call_text, count, entity_id, mapped_by) wird
        entity_id die hoechste Figur (wie call_text_mappings)."""
        self._all_data = [
            (r[0], r[1], written[r[0]][0], mapped_by) if r[0] in written else r
            for r in self._all_data]
        self._figure_sets.update(written)

    def _on_confirm_selected(self):
        """Bestaetigt die Auto-Vorschlaege fuer alle markierten Zeilen.

        Geeignet, wenn der Filter bereits korrekt vorschlaegt (gruene/gelbe Zeilen):
        Zeilen selektieren (Ctrl/Shift+Click), Button — die Vorschlaege werden
        direkt in die DB geschrieben und die Zeile als bestaetigt markiert.
        """
        import time
        _t_start = time.perf_counter()

        rows = sorted({idx.row() for idx in self._table.selectedIndexes()})
        # (raw_text, [entity_id, ...]) je bestaetigbarer Zeile einsammeln.
        pairs = []
        confirmed_texts = {}   # call_text -> Figuren-Menge (hoechste zuerst)
        confirmed_rows = []    # View-Zeilenindizes der bestaetigten Zeilen
        for row in rows:
            item0 = self._table.item(row, 0)
            item2 = self._table.item(row, 2)
            if not item0 or not item2:
                continue
            raw_text = item0.data(Qt.UserRole)
            current  = self._figures(item2, Qt.UserRole)
            # Nur Zeilen mit echter Ziel-Figur bestaetigen (im Normalfall der
            # Einzel-Vorschlag). Split-Marker und "keine Zuordnung" ueberspringen.
            if not current or current == (self._SPLIT,):
                continue
            pairs.append((raw_text, list(current)))
            confirmed_texts[raw_text] = list(current)
            confirmed_rows.append(row)
        _t_collect = time.perf_counter()

        confirmed = 0
        if pairs:
            # EIN Batch-Commit statt eines Commits je Zeile (frueher bis ~0,5 s).
            confirmed = self.db.set_call_text_figures_bulk(pairs, mapped_by="manual")
        _t_write = time.perf_counter()

        if confirmed > 0:
            # KEIN Voll-Requery + Voll-Reload mehr (frueher ~3 s: die suggest()-
            # Schleife lief ueber alle ~10k ungemappten Texte neu). Stattdessen
            # das In-Memory-Modell fuer die bestaetigten Texte aktualisieren ...
            self._patch_written(confirmed_texts, "manual")

            if self._combo_filter.currentData() == self._F_UNMAPPED:
                # Im "Nicht gemappt"-Filter fallen die bestaetigten Zeilen nur weg
                # -> gezielt entfernen statt die ganze (~10k Zeilen) Tabelle neu zu
                # bauen. Von hinten nach vorne, damit die Indizes stabil bleiben.
                self._table.setSortingEnabled(False)
                self._table.setUpdatesEnabled(False)
                for row in sorted(confirmed_rows, reverse=True):
                    self._table.removeRow(row)
                self._table.setUpdatesEnabled(True)
                self._table.setSortingEnabled(True)
                self._apply_column_filters()   # Info-Zeile + aktive Suchfilter
            else:
                # "Gemappt"/"Alle": bestaetigte Zeilen bleiben sichtbar (Status
                # aendert sich) -> voller, aber dank Suggest-Cache billiger Aufbau.
                self._load_table()
        _t_reload = time.perf_counter()

        print(f"[Call-Mapping] Confirm selected: {confirmed} Zeilen | "
              f"sammeln {(_t_collect-_t_start)*1000:.0f}ms, "
              f"schreiben {(_t_write-_t_collect)*1000:.0f}ms, "
              f"reload {(_t_reload-_t_write)*1000:.0f}ms, "
              f"gesamt {(_t_reload-_t_start)*1000:.0f}ms")

        if confirmed == 0:
            QMessageBox.information(
                self, _t("call_mapping_title"),
                _t("call_mapping_confirm_none_selected")
            )
        else:
            QMessageBox.information(
                self, _t("call_mapping_title"),
                _t("call_mapping_confirmed_n", count=confirmed)
            )

    def _suggestion_differs(self, call_text) -> bool:
        """Vorschlag weicht von der Menge ab, siehe sequence_mapper.suggestion_differs."""
        return suggestion_differs(self._set_cache.get(call_text),
                                  self._figure_sets.get(call_text))

    def _is_changed(self, item2) -> bool:
        """Ungespeicherte Figuren-Wahl in dieser Figur-Zelle: aktuelle Menge
        != Lademenge (Menge, Reihenfolge egal)."""
        return (set(self._figures(item2, Qt.UserRole))
                != set(self._figures(item2, Qt.UserRole + 1)))

    def _has_unsaved_edits(self) -> bool:
        """True, wenn irgendeine Zeile eine ungespeicherte Figuren-Wahl hat."""
        for row in range(self._table.rowCount()):
            item2 = self._table.item(row, 2)
            if item2 is not None and self._is_changed(item2):
                return True
        return False

    def _on_optimize(self):
        """Knopf "Optimieren" (intern#97): uebernimmt die Mengen-Vorschlaege der
        gewaehlten Gruppen nach Rueckfrage als mapped_by='inferred'."""
        # Das Nachladen der Tabelle verwirft ungespeicherte Picker-Aenderungen
        # -> vorher fragen.
        if self._has_unsaved_edits() and QMessageBox.question(
                self, _t("call_mapping_title"),
                _t("call_mapping_optimize_discard"),
                QMessageBox.Yes | QMessageBox.No,
                QMessageBox.No) != QMessageBox.Yes:
            return
        groups = optimize_groups((r[0] for r in self._all_data),
                                 self._set_cache, self._figure_sets)
        if not any(groups.values()):
            QMessageBox.information(self, _t("call_mapping_title"),
                                    _t("call_mapping_optimize_nothing"))
            return
        with owned_dialog(CallMappingOptimizeDialog(
                {key: len(texts) for key, texts in groups.items()}, parent=self)) as dlg:
            if dlg.exec() != QDialog.Accepted:
                return
            import time
            _t_start = time.perf_counter()
            written_sets = {ct: self._rank_figures(sug)
                            for key in dlg.chosen_groups()
                            for ct, sug in groups[key].items()}
        if not written_sets:
            return
        # EINE Transaktion (TIC-0025: kurz genug fuer den Main-Thread)
        # intern#278: set_call_text_figures_bulk zieht die Ebene der betroffenen
        # Sequenzen selbst nach (kein globales recompute_sequence_max_to mehr)
        written = self.db.set_call_text_figures_bulk(written_sets.items(),
                                                     mapped_by="inferred")
        _t_write = time.perf_counter()
        self._wrote_assignments = True
        # KEIN Voll-Requery (wie _on_confirm_selected): nur die geschriebenen
        # Texte im In-Memory-Modell nachziehen. Die Mengen-Vorschlaege bleiben,
        # die uebernommenen Zeilen fallen so aus "Vorschlag weicht ab" heraus.
        self._patch_written(written_sets, "inferred")
        self._load_table()
        _t_reload = time.perf_counter()
        print(f"[Call-Mapping] Optimieren: {written} Zeilen | "
              f"schreiben+Baender {(_t_write-_t_start)*1000:.0f}ms, "
              f"reload {(_t_reload-_t_write)*1000:.0f}ms")
        QMessageBox.information(self, _t("call_mapping_title"),
                                _t("call_mapping_optimize_done", count=written))

    def _on_save(self):
        """Speichert geaenderte Zuordnungen; fuehrt Splits durch; loescht entfernte."""
        saved = 0
        deleted = 0
        split_seqs = 0
        split_occ = 0
        pairs = []      # intern#278: gesammelt schreiben, einmal nachziehen

        for row in range(self._table.rowCount()):
            item0 = self._table.item(row, 0)
            item2 = self._table.item(row, 2)
            if not item0 or not item2:
                continue

            if not self._is_changed(item2):
                continue  # unveraendert (Menge, Reihenfolge egal)
            raw_text = item0.data(Qt.UserRole)
            current  = self._figures(item2, Qt.UserRole)

            if current == (self._SPLIT,):
                s, o = self.db.split_sequence_call_at_comma(raw_text)
                split_seqs += s
                split_occ  += o
            elif current:
                pairs.append((raw_text, list(current)))
                saved += 1
            else:
                # Mapping entfernen (User hat auf "keine Zuordnung" geaendert)
                pairs.append((raw_text, []))
                deleted += 1

        if pairs:
            self.db.set_call_text_figures_bulk(pairs, mapped_by="manual")

        # intern#177: keine Bestaetigungsmeldung mehr (ein Klick weniger); das
        # Ergebnis ist in Sequenzliste und Sequenz-Detail sofort sichtbar.
        print(f"[Call-Mapping] {saved} gespeichert, {deleted} entfernt, "
              f"{split_occ} Splits in {split_seqs} Sequenzen")
        self._split_done = split_occ > 0
        self.accept()
