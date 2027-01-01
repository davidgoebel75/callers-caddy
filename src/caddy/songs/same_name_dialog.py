"""Meldungen zu gleichnamigen Song-Dateien (intern#245).

Die Regeln stehen in song_files. Zirkelfrei: keine Rueckbezuege auf main.py.
"""
import os

from PySide6.QtWidgets import (
    QDialog, QVBoxLayout, QLabel, QTreeWidget, QTreeWidgetItem,
    QDialogButtonBox, QMessageBox,
)

from i18n import _t
from ui_helpers import owned_dialog
from caddy.songs import song_files


def confirm_chosen_file(parent, paths, filepath: str) -> bool:
    """Fragt nach, wenn die gewaehlte Datei spaeter nicht gespielt wuerde.
    True = zuordnen."""
    problem, played = song_files.check_chosen_file(paths, filepath)
    if problem is None:
        return True
    if problem == song_files.SHADOWED:
        text = _t("song_file_shadowed_text",
                  chosen=os.path.normpath(filepath),
                  played=os.path.normpath(played))
    else:
        text = _t("song_file_outside_text", chosen=os.path.normpath(filepath))
    msg = QMessageBox(parent)
    msg.setIcon(QMessageBox.Warning)
    msg.setWindowTitle(_t("song_file_warning_title"))
    msg.setText(text)
    assign = msg.addButton(_t("song_file_btn_assign"), QMessageBox.AcceptRole)
    cancel = msg.addButton(_t("btn_cancel"), QMessageBox.RejectRole)
    msg.setDefaultButton(cancel)
    msg.setEscapeButton(cancel)
    with owned_dialog(msg):
        msg.exec()
        return msg.clickedButton() is assign


class SameNameDialog(QDialog):
    """Ergebnis des Re-index: Songs, zu denen mehrere Dateien passen."""

    def __init__(self, summary: str, same_name: list, titles: dict,
                 parent=None):
        """titles: song_id -> Songtitel."""
        super().__init__(parent)
        self.setWindowTitle(_t("reindex_done_title"))
        self.resize(760, 460)
        layout = QVBoxLayout(self)
        for text in (summary, _t("reindex_same_name_hint")):
            label = QLabel(text)
            label.setWordWrap(True)
            layout.addWidget(label)

        self.tree = QTreeWidget()
        self.tree.setHeaderHidden(True)
        # Lange Pfade waagerecht scrollen statt abschneiden
        self.tree.header().setStretchLastSection(False)
        for entry in same_name:
            title = titles.get(entry.song_id) or entry.filename
            song = QTreeWidgetItem([f"#{entry.song_id}  {title}"])
            for path in entry.files:
                played = bool(entry.played) and song_files.same_file(
                    entry.played, path)
                text = os.path.normpath(path)
                item = QTreeWidgetItem(
                    [_t("reindex_same_name_played", path=text)
                     if played else text])
                item.setToolTip(0, text)
                if played:
                    font = item.font(0)
                    font.setBold(True)
                    item.setFont(0, font)
                song.addChild(item)
            if not entry.played:
                song.addChild(QTreeWidgetItem(
                    [_t("reindex_same_name_none_played")]))
            self.tree.addTopLevelItem(song)
        self.tree.expandAll()
        self.tree.resizeColumnToContents(0)
        layout.addWidget(self.tree, 1)

        box = QDialogButtonBox(QDialogButtonBox.Ok)
        box.button(QDialogButtonBox.Ok).setText(_t("btn_ok"))
        box.accepted.connect(self.accept)
        layout.addWidget(box)


def show_same_name_files(parent, summary: str, same_name: list, titles: dict):
    with owned_dialog(SameNameDialog(summary, same_name, titles, parent)) as dlg:
        dlg.exec()
