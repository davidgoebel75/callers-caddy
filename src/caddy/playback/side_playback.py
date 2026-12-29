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

# Starten einen eigenen Lauf und markieren ihn bis zu dessen Ende
_MARK_RUN = frozenset({PLAYER_AUDITION, LOOP_FINDER_AUDITION, ZIP_AUDITION})


@dataclass(frozen=True)
class SidePlaybackState:
    reasons: frozenset = frozenset()
    # Loop Finder hat die Rules gesperrt; frei, wenn der Lauf endet
    loop_finder_rules_held: bool = False
    # Lauf ist ein Vorhoeren: Das Song-Ende bleibt still, auch wenn der Grund
    # vorher endet (der Tick sieht den Stopp erst danach)
    run_is_audition: bool = False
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
        return bool(self.reasons - {BREAK_MUSIC})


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
class RunEnded:
    """Der Lauf endet, ohne dass ein Song-Ende kommt: anderer Song geladen
    (intern#320), frischer Play-Start, Stopp aus der Pause, Ende der
    Wartemusik, Ende unter Beat Snap."""


@dataclass(frozen=True)
class SuppressFeedbackForSession:
    """Feedback-Dialog bis zum Programmende nicht mehr zeigen."""


Action = Enter | Leave | SongStopped | RunEnded | SuppressFeedbackForSession


# Ereignisse am Song-Ende
FEEDBACK = "feedback"           # Feedback-Dialog darf erscheinen
SONG_STOPPED = "song_stopped"   # Trigger song_stopped feuern


@dataclass(frozen=True)
class SuspendRules:
    reason: str


@dataclass(frozen=True)
class ResumeRules:
    reason: str


def _end_run(state: SidePlaybackState) -> tuple[SidePlaybackState, tuple]:
    """Lauf zu Ende: Markierung weg, Loop-Finder-Vorhoeren vorbei. Die anderen
    Gruende beendet, wer sie begonnen hat."""
    events = ()
    if state.loop_finder_rules_held:
        events = (ResumeRules(LOOP_FINDER_AUDITION),)
    return replace(state, reasons=state.reasons - {LOOP_FINDER_AUDITION},
                   loop_finder_rules_held=False, run_is_audition=False), events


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
            if reason in _MARK_RUN:
                state = replace(state, run_is_audition=True)
            return replace(state, reasons=state.reasons | {reason}), events
        case Leave(reason):
            events = ()
            if reason in _RULES_WHILE_ACTIVE and reason in state.reasons:
                events = (ResumeRules(reason),)
            return replace(state, reasons=state.reasons - {reason}), events
        case SongStopped(silent):
            silent = silent or state.run_is_audition or bool(state.reasons)
            feedback_off = state.feedback_off_session
            state, events = _end_run(state)
            if not silent:
                if not feedback_off:
                    events += (FEEDBACK,)
                events += (SONG_STOPPED,)
            return state, events
        case RunEnded():
            return _end_run(state)
        case SuppressFeedbackForSession():
            return replace(state, feedback_off_session=True), ()
    raise TypeError(f"Unbekannte Aktion: {action!r}")
