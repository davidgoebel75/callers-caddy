"""Dialog: Hauptdatei je Variantengruppe waehlen (intern#307 S3).

Eine Tabellenzeile je Gruppe; in der Spalte "Hauptdatei" waehlt der Nutzer,
welche Datei der Song wird (die anderen werden Varianten) oder ob die Dateien
getrennte Songs bleiben. Vorausgewaehlt ist der Vorschlag aus group_variants().
"""

from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (QAbstractItemView, QComboBox, QDialog,
                               QHBoxLayout, QHeaderView, QLabel, QPushButton,
                               QTableWidget, QTableWidgetItem, QVBoxLayout)

from i18n import _t
from migration.sqview_variants import CLEAR, ENTRY, OPEN

_STATUS_ORDER = {OPEN: 0, ENTRY: 1, CLEAR: 2}
_STAR = "★"


def _file_caption(f) -> str:
    """Anzeige einer Datei im Auswahlfeld: Zusatz, Stern bei Einstellungen."""
    text = _t("mig_sqv_var_no_suffix") if f.is_main else f.label_text
    return f"{text} {_STAR}" if f.has_settings else text


class VariantDialog(QDialog):
    """Liefert nach exec() in .choices {Gruppen-Schluessel: Index | None}."""

    def __init__(self, groups: list, parent=None):
        super().__init__(parent)
        self.setWindowTitle(_t("mig_sqv_var_title", count=len(groups)))
        self.resize(900, 600)
        # Offene Gruppen zuerst, dann nach Titel
        self._groups = sorted(groups, key=lambda g: (_STATUS_ORDER[g.status],
                                                     g.title.lower()))
        self._combos = []
        self.choices: dict = {}

        lay = QVBoxLayout(self)
        intro = QLabel(_t("mig_sqv_var_intro", star=_STAR))
        intro.setWordWrap(True)
        lay.addWidget(intro)

        table = QTableWidget(len(self._groups), 4, self)
        table.setHorizontalHeaderLabels([
            _t("mig_sqv_var_col_song"), _t("mig_sqv_var_col_files"),
            _t("mig_sqv_var_col_status"), _t("mig_sqv_var_col_main")])
        table.verticalHeader().setVisible(False)
        table.setSelectionMode(QAbstractItemView.NoSelection)
        table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        head = table.horizontalHeader()
        head.setSectionResizeMode(0, QHeaderView.Stretch)
        head.setSectionResizeMode(1, QHeaderView.ResizeToContents)
        head.setSectionResizeMode(2, QHeaderView.ResizeToContents)
        head.setSectionResizeMode(3, QHeaderView.Interactive)
        table.setColumnWidth(3, 300)

        status_text = {CLEAR: _t("mig_sqv_var_status_clear"),
                       ENTRY: _t("mig_sqv_var_status_entry"),
                       OPEN: _t("mig_sqv_var_status_open")}
        for row, g in enumerate(self._groups):
            item = QTableWidgetItem(g.title)
            item.setToolTip("\n".join(f.stem for f in g.files))
            table.setItem(row, 0, item)
            table.setItem(row, 1, QTableWidgetItem(str(len(g.files))))
            table.setItem(row, 2, QTableWidgetItem(status_text[g.status]))
            combo = QComboBox()
            combo.addItem(_t("mig_sqv_var_separate"), None)
            for i, f in enumerate(g.files):
                combo.addItem(_file_caption(f), i)
                combo.setItemData(i + 1, f.stem, Qt.ToolTipRole)
            if g.default_main is not None:
                combo.setCurrentIndex(g.default_main + 1)
            table.setCellWidget(row, 3, combo)
            self._combos.append(combo)
        lay.addWidget(table)

        buttons = QHBoxLayout()
        buttons.addStretch(1)
        btn_apply = QPushButton(_t("mig_sqv_var_btn_apply"))
        btn_apply.setDefault(True)
        btn_apply.clicked.connect(self._apply)
        btn_sep = QPushButton(_t("mig_sqv_var_btn_all_separate"))
        btn_sep.clicked.connect(self._all_separate)
        btn_cancel = QPushButton(_t("mig_sqv_var_btn_cancel"))
        btn_cancel.clicked.connect(self.reject)
        for b in (btn_apply, btn_sep, btn_cancel):
            buttons.addWidget(b)
        lay.addLayout(buttons)

    def _apply(self):
        self.choices = {g.key: c.currentData()
                        for g, c in zip(self._groups, self._combos)}
        self.accept()

    def _all_separate(self):
        self.choices = {g.key: None for g in self._groups}
        self.accept()
