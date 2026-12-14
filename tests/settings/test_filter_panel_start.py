"""Einstellung "Filterspalte beim Start" im Einstellungsdialog (intern#299).

Das Verhalten im Sequenzen-Fenster pruefen die Tests in
tests/sequences/test_sequences_widget_filterspalte.py.
"""
from i18n import _t


def test_startzustand_im_einstellungsdialog(qapp, keep):
    from settings_dialog import _SettingRow

    combo = keep(_SettingRow("sequences", "filter_panel_start", "closed").widget)
    assert [combo.itemData(i) for i in range(combo.count())] == ["last", "open", "closed"]
    assert combo.currentData() == "closed"
    assert combo.itemText(0) == _t("filter_panel_start_last")
