"""Nebenwiedergabe: Zustand und Uebergaenge, ohne Qt (intern#306).

Eine Nebenwiedergabe zaehlt nicht als gespielt (GLOSSARY.md). Ob ein Play in
die Historie kommt, ob am Song-Ende der Feedback-Dialog erscheint und ob
song_stopped feuert, entscheidet dieser Reducer aus benannten Gruenden.

reduce(state, action) -> (neuer Zustand, Ereignisse). main.py ist der einzige
Ort, der dispatcht, und fuehrt die Ereignisse aus.
"""
from dataclasses import dataclass, replace

QT_FREE = True

# Gruende einer Nebenwiedergabe. Bei den Gruenden, die Rules sperren, ist der
# Wert zugleich der Grund fuer rule_engine.suspend()/resume().
PLAYER_AUDITION = "player_audition"
LOOP_FINDER_AUDITION = "loop_finder_audition"
ZIP_AUDITION = "zip_audition"
LYRIC_SYNC = "lyric_sync"
BEAT_SNAP = "beat_snap"
BREAK_MUSIC = "break_music"

# Sperren die Rules, solange sie aktiv sind
_RULES_WHILE_ACTIVE = frozenset({ZIP_AUDITION, LYRIC_SYNC, BREAK_MUSIC})


@dataclass(frozen=True)
class SidePlaybackState:
    reasons: frozenset = frozenset()
    # Loop Finder hat die Rules gesperrt; frei am Song-Ende oder Songwechsel
    loop_finder_rules_held: bool = False
    # Lauf ist ein Vorhoeren (Player, Loop Finder): kein Feedback, kein
    # song_stopped am Song-Ende, auch wenn das Vorhoeren vorher endet
    run_is_audition: bool = False
    # Wartemusik: kein Feedback am naechsten Song-Ende
    break_feedback_latch: bool = False
    # "Heute nicht mehr fragen" im Feedback-Dialog
    feedback_off_session: bool = False

    @property
    def logs_history(self) -> bool:
        """Kommt ein Play jetzt in die Historie?"""
        return not self.reasons

    @property
    def ignores_song_end(self) -> bool:
        """Song-Ende nicht auswerten (Beat-Snap-Dialog ist modal offen).
        Liest der 50-ms-Tick, darum nur ein Mengentest."""
        return BEAT_SNAP in self.reasons

    @property
    def side_playback_besides_break(self) -> bool:
        """Laeuft eine Nebenwiedergabe ausser der Wartemusik? Dann ist ein
        Play kein Signal, dass die Pause vorbei ist."""
        return self.run_is_audition or bool(self.reasons - {BREAK_MUSIC})


@dataclass(frozen=True)
class Enter:
    """Grund beginnt."""
    reason: str


@dataclass(frozen=True)
class Leave:
    """Grund endet."""
    reason: str


@dataclass(frozen=True)
class SongStopped:
    """Song-Ende oder Stopp (_trigger_song_stopped)."""
    silent: bool = False


@dataclass(frozen=True)
class SongChanged:
    """Ein anderer Song wird geladen. Beendet den laufenden ohne Song-Ende
    (intern#320)."""


@dataclass(frozen=True)
class SuppressFeedbackForSession:
    """Feedback-Dialog bis zum Programmende nicht mehr zeigen."""


Action = Enter | Leave | SongStopped | SongChanged | SuppressFeedbackForSession


# Ereignisse am Song-Ende
FEEDBACK = "feedback"           # Feedback-Dialog darf erscheinen
SONG_STOPPED = "song_stopped"   # Trigger song_stopped feuern


@dataclass(frozen=True)
class SuspendRules:
    reason: str


@dataclass(frozen=True)
class ResumeRules:
    reason: str


def reduce(state: SidePlaybackState,
           action: Action) -> tuple[SidePlaybackState, tuple]:
    match action:
        case Enter(reason):
            events = ()
            if reason in _RULES_WHILE_ACTIVE and reason not in state.reasons:
                events = (SuspendRules(reason),)
            if (reason == LOOP_FINDER_AUDITION
                    and not state.loop_finder_rules_held):
                events += (SuspendRules(reason),)
                state = replace(state, loop_finder_rules_held=True)
            if reason in (PLAYER_AUDITION, LOOP_FINDER_AUDITION):
                state = replace(state, run_is_audition=True)
            if reason == BREAK_MUSIC:
                state = replace(state, break_feedback_latch=True)
            return replace(state, reasons=state.reasons | {reason}), events
        case Leave(reason):
            events = ()
            if reason in _RULES_WHILE_ACTIVE and reason in state.reasons:
                events = (ResumeRules(reason),)
            if reason == BREAK_MUSIC:
                state = replace(state, break_feedback_latch=False)
            return replace(state, reasons=state.reasons - {reason}), events
        case SongStopped(silent):
            events = ()
            if state.loop_finder_rules_held:
                events = (ResumeRules(LOOP_FINDER_AUDITION),)
            if not silent:
                if not (state.run_is_audition or state.break_feedback_latch
                        or state.feedback_off_session):
                    events += (FEEDBACK,)
                if not state.run_is_audition:
                    events += (SONG_STOPPED,)
            return replace(state, loop_finder_rules_held=False,
                           run_is_audition=False,
                           break_feedback_latch=False), events
        case SongChanged():
            events = ()
            # Nur das Loop-Finder-Vorhoeren endet mit dem alten Song. Das
            # Player-Vorhoeren (BL-074) ueberdauert das Laden.
            if state.loop_finder_rules_held:
                events = (ResumeRules(LOOP_FINDER_AUDITION),)
                state = replace(state, loop_finder_rules_held=False,
                                run_is_audition=False)
            return replace(state, break_feedback_latch=False), events
        case SuppressFeedbackForSession():
            return replace(state, feedback_off_session=True), ()
    raise TypeError(f"Unbekannte Aktion: {action!r}")
