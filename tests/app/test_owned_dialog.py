"""owned_dialog raeumt einen Dialog nach dem with-Block ab (intern#304).

Ohne das bleibt ein Dialog mit Parent nach exec() am Parent haengen; nach
einigen solchen Dialogen stuerzte die App ab (intern#303).
"""
import pytest
import shiboken6
from PySide6.QtCore import QCoreApplication, QEvent
from PySide6.QtWidgets import QDialog, QLineEdit, QWidget

from ui_helpers import owned_dialog


def _abraeumen():
    QCoreApplication.sendPostedEvents(None, QEvent.DeferredDelete)


def test_dialog_ist_im_block_lesbar_und_danach_weg(qapp, keep):
    parent = keep(QWidget())
    with owned_dialog(QDialog(parent)) as dlg:
        feld = QLineEdit("Wert", dlg)
        _abraeumen()                      # im Block bleibt er stehen
        assert feld.text() == "Wert"
    _abraeumen()
    assert not shiboken6.isValid(dlg)
    assert parent.findChildren(QDialog) == []


def test_dialog_ist_auch_nach_einer_ausnahme_weg(qapp, keep):
    parent = keep(QWidget())
    with pytest.raises(RuntimeError):
        with owned_dialog(QDialog(parent)) as dlg:
            raise RuntimeError("Fehler im Block")
    _abraeumen()
    assert not shiboken6.isValid(dlg)
