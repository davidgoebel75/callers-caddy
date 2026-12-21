"""Die ceder.net-Suche sitzt als Knopf im Tab "Ohne Lyrics" (intern#321)."""
import pytest
from PySide6.QtCore import QSettings

from potential_widget import PotentialWidget
from song_db import Song, SongDatabase


@pytest.mark.parametrize("enabled", [True, False])
def test_knopf_nur_mit_schalter(keep, tmp_path, monkeypatch, enabled):
    db = keep(SongDatabase(str(tmp_path / "t.db")))
    monkeypatch.setattr(db, "potential_singing_no_lyrics",
                        lambda: [(1, "Hello Mary Lou", "hello.mp3")])
    monkeypatch.setattr(db, "get_by_id", lambda sid: Song(id=sid, title="Hello Mary Lou"))
    settings = QSettings(str(tmp_path / "t.ini"), QSettings.IniFormat)
    settings.setValue("network/ceder_lookup_enabled", "true" if enabled else "false")
    pw = keep(PotentialWidget(db, settings=settings))
    pw.show()
    started = []
    monkeypatch.setattr(pw, "_ceder_start_lookup", started.append)

    pw._start_goto("singing_no_lyrics")
    tw = pw._tab_widgets["singing_no_lyrics"]
    button = tw["btn_fix_sel"]
    assert button.isVisible() is enabled
    assert tw["btn_fix_all"].isVisible()      # Krabbelkiste bleibt
    assert not button.isEnabled()             # erst mit markiertem Song
    if enabled:
        tw["table"].selectRow(0)
        button.click()
        assert started == [tw]
