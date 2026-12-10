"""Nebenwiedergabe als Reducer (intern#306): Tabellentests ohne qapp.

Die Tabelle SONG_ENDE haelt das Verhalten am Song-Ende je Grund fest, wie es
der alte Code mit sechs Flags im Hauptfenster hatte (PR 1: 1:1).
"""
import pytest

from caddy.playback.side_playback import (
    BEAT_SNAP, BREAK_MUSIC, FEEDBACK, LOOP_FINDER_AUDITION, LYRIC_SYNC,
    PLAYER_AUDITION, SONG_STOPPED, ZIP_AUDITION, Enter, Leave, SidePlaybackState,
    ResumeRules, SongStopped, SuppressFeedbackForSession, SuspendRules, reduce,
)

ALLE_GRUENDE = (PLAYER_AUDITION, LOOP_FINDER_AUDITION, ZIP_AUDITION, LYRIC_SYNC, BEAT_SNAP,
                BREAK_MUSIC)


def lauf(*aktionen, state=None):
    """Spielt Aktionen ab, liefert Endzustand und alle Ereignisse."""
    state = state or SidePlaybackState()
    ereignisse = []
    for aktion in aktionen:
        state, neu = reduce(state, aktion)
        ereignisse.extend(neu)
    return state, ereignisse


def test_ohne_nebenwiedergabe_kommt_play_in_die_historie():
    assert SidePlaybackState().logs_history


@pytest.mark.parametrize("grund", ALLE_GRUENDE)
def test_jeder_grund_haelt_play_aus_der_historie(grund):
    state, _ = lauf(Enter(grund))
    assert not state.logs_history
    state, _ = lauf(Leave(grund), state=state)
    assert state.logs_history


def test_endet_ein_grund_bleibt_der_andere_wirksam():
    """Ueberlappung: Sync-Modus aktiv, Loop-Finder-Vorhoeren gestoppt. Frueher
    setzte jeder Grund den einen Boolean auf False, der naechste Play landete
    in der Historie."""
    state, _ = lauf(Enter(LYRIC_SYNC), Enter(LOOP_FINDER_AUDITION), Leave(LOOP_FINDER_AUDITION))
    assert not state.logs_history


@pytest.mark.parametrize("grund", (ZIP_AUDITION, LYRIC_SYNC, BREAK_MUSIC))
def test_rules_gesperrt_solange_der_grund_aktiv_ist(grund):
    _, ereignisse = lauf(Enter(grund), Leave(grund))
    assert ereignisse == [SuspendRules(grund), ResumeRules(grund)]


@pytest.mark.parametrize("grund", (PLAYER_AUDITION, BEAT_SNAP))
def test_grund_ohne_rule_sperre(grund):
    _, ereignisse = lauf(Enter(grund), Leave(grund))
    assert ereignisse == []


def test_zweimal_betreten_sperrt_einmal():
    """Jedes suspend() braucht genau ein resume() (Nested-Counter der
    Rule-Engine): ein zweites Enter darf nicht noch einmal sperren."""
    _, ereignisse = lauf(Enter(ZIP_AUDITION), Enter(ZIP_AUDITION), Leave(ZIP_AUDITION), Leave(ZIP_AUDITION))
    assert ereignisse == [SuspendRules(ZIP_AUDITION), ResumeRules(ZIP_AUDITION)]


def test_verlassen_ohne_betreten_gibt_nichts_frei():
    _, ereignisse = lauf(Leave(LYRIC_SYNC))
    assert ereignisse == []


def test_loop_finder_sperrt_bis_song_ende():
    """Das Stoppen des Loop-Finder-Vorhoerens gibt die Rules nicht frei: der
    song_stopped-Trigger, den das Stoppen ausloest, soll noch gesperrt sein."""
    state, ereignisse = lauf(Enter(LOOP_FINDER_AUDITION), Leave(LOOP_FINDER_AUDITION))
    assert ereignisse == [SuspendRules(LOOP_FINDER_AUDITION)]
    _, ereignisse = lauf(SongStopped(), state=state)
    assert ResumeRules(LOOP_FINDER_AUDITION) in ereignisse


def test_loop_finder_nach_player_vorhoeren_sperrt_trotzdem():
    """Frueher verhinderte der gemeinsame Audition-Latch das Sperren, wenn
    vorher der Player vorhoerte."""
    _, ereignisse = lauf(Enter(PLAYER_AUDITION), Enter(LOOP_FINDER_AUDITION))
    assert ereignisse == [SuspendRules(LOOP_FINDER_AUDITION)]


def test_song_ende_nach_player_vorhoeren_gibt_fremde_sperre_nicht_frei():
    """Frueher gab das Song-Ende nach einem Vorhoeren 'loop_finder_audition'
    frei, sobald irgendein Grund die Rules sperrte, etwa der Sync-Modus."""
    _, ereignisse = lauf(Enter(LYRIC_SYNC), Enter(PLAYER_AUDITION),
                         Leave(PLAYER_AUDITION), SongStopped())
    assert not any(isinstance(e, ResumeRules) for e in ereignisse)


def gesperrt(ereignisse):
    """Gruende, die nach den Ereignissen die Rules noch sperren."""
    offen = []
    for e in ereignisse:
        if isinstance(e, SuspendRules):
            offen.append(e.reason)
        elif isinstance(e, ResumeRules):
            offen.remove(e.reason)
    return bool(offen)


# Verhalten am Song-Ende je Grund, wie im alten Code (Spec-Tabelle).
# song_stopped "ja" bei gesperrten Rules heisst: die Rule-Engine schluckt ihn.
SONG_ENDE = [
    # Grund, Ablauf bis zum Song-Ende, Feedback, song_stopped, Rules gesperrt
    ("Player-Vorhoeren", (Enter(PLAYER_AUDITION), Leave(PLAYER_AUDITION)),
     False, False, False),
    ("Loop-Finder-Vorhoeren", (Enter(LOOP_FINDER_AUDITION), Leave(LOOP_FINDER_AUDITION)),
     False, False, True),
    ("ZIP_AUDITION-Vorhoeren", (Enter(ZIP_AUDITION),), True, True, True),
    ("Sync-Modus", (Enter(LYRIC_SYNC),), True, True, True),
    ("Wartemusik", (Enter(BREAK_MUSIC),), False, True, True),
]


@pytest.mark.parametrize("grund, ablauf, feedback, song_stopped, rules",
                         SONG_ENDE, ids=[z[0] for z in SONG_ENDE])
def test_song_ende_je_grund(grund, ablauf, feedback, song_stopped, rules):
    state, vorher = lauf(*ablauf)
    _, am_ende = lauf(SongStopped(), state=state)
    assert (FEEDBACK in am_ende) is feedback
    assert (SONG_STOPPED in am_ende) is song_stopped
    # Rules gesperrt, waehrend song_stopped ausgewertet wird: vor der Freigabe
    assert gesperrt(vorher) is rules


def test_ohne_nebenwiedergabe_feedback_und_song_stopped():
    _, ereignisse = lauf(SongStopped())
    assert FEEDBACK in ereignisse and SONG_STOPPED in ereignisse


def test_beat_snap_ignoriert_das_song_ende():
    state, _ = lauf(Enter(BEAT_SNAP))
    assert state.ignores_song_end
    state, _ = lauf(Leave(BEAT_SNAP), state=state)
    assert not state.ignores_song_end


def test_vorhoeren_markiert_den_lauf_nur_bis_zum_song_ende():
    state, _ = lauf(Enter(PLAYER_AUDITION), Leave(PLAYER_AUDITION),
                    SongStopped())
    _, ereignisse = lauf(SongStopped(), state=state)
    assert FEEDBACK in ereignisse and SONG_STOPPED in ereignisse


def test_wartemusik_latch_gilt_nur_fuer_ein_song_ende():
    """Altes Verhalten: der Latch wird am ersten Song-Ende verbraucht, auch
    wenn die Wartemusik weiterlaeuft."""
    state, _ = lauf(Enter(BREAK_MUSIC), SongStopped())
    _, ereignisse = lauf(SongStopped(), state=state)
    assert FEEDBACK in ereignisse


def test_wartemusik_verlassen_loescht_den_latch():
    state, _ = lauf(Enter(BREAK_MUSIC), Leave(BREAK_MUSIC))
    _, ereignisse = lauf(SongStopped(), state=state)
    assert FEEDBACK in ereignisse


def test_feedback_fuer_heute_aus():
    state, _ = lauf(SuppressFeedbackForSession(), SongStopped())
    _, ereignisse = lauf(SongStopped(), state=state)
    assert FEEDBACK not in ereignisse
    assert SONG_STOPPED in ereignisse


def test_still_nur_aufraeumen():
    """Song geloescht (intern#212): kein Feedback, kein song_stopped, aber
    Latch verbraucht und Loop-Finder-Sperre frei."""
    state, _ = lauf(Enter(LOOP_FINDER_AUDITION), Leave(LOOP_FINDER_AUDITION))
    state, ereignisse = lauf(SongStopped(silent=True), state=state)
    assert ereignisse == [ResumeRules(LOOP_FINDER_AUDITION)]
    _, ereignisse = lauf(SongStopped(), state=state)
    assert FEEDBACK in ereignisse and SONG_STOPPED in ereignisse


@pytest.mark.parametrize("ablauf, erwartet", [
    ((), False),
    ((Enter(BREAK_MUSIC),), False),
    ((Enter(LYRIC_SYNC),), True),
    ((Enter(BREAK_MUSIC), Enter(ZIP_AUDITION)), True),
    # Vorhoeren beendet, Lauf aber noch markiert
    ((Enter(PLAYER_AUDITION), Leave(PLAYER_AUDITION)), True),
], ids=["nichts", "nur Wartemusik", "Sync-Modus", "Wartemusik und ZIP_AUDITION",
        "Vorhoeren-Lauf"])
def test_nebenwiedergabe_ausser_wartemusik(ablauf, erwartet):
    """Ein Play waehrend Vorhoeren oder Testlauf beendet keine Pause
    (_end_break_on_manual_play)."""
    state, _ = lauf(*ablauf)
    assert state.side_playback_besides_break is erwartet


def test_still_ohne_nebenwiedergabe_meldet_nichts():
    _, ereignisse = lauf(SongStopped(silent=True))
    assert ereignisse == []


def test_loop_finder_sperre_wird_nur_einmal_freigegeben():
    """Nach dem Song-Ende gibt ein weiteres Song-Ende nichts mehr frei; ein
    neues Vorhoeren sperrt wieder (jedes suspend() genau ein resume())."""
    state, _ = lauf(Enter(LOOP_FINDER_AUDITION), Leave(LOOP_FINDER_AUDITION),
                    SongStopped())
    state, ereignisse = lauf(SongStopped(), state=state)
    assert not any(isinstance(e, ResumeRules) for e in ereignisse)
    _, ereignisse = lauf(Enter(LOOP_FINDER_AUDITION), state=state)
    assert ereignisse == [SuspendRules(LOOP_FINDER_AUDITION)]
