"""intern#320: Actions einer Rule laufen in der angezeigten Reihenfolge, auch
wenn eine verschobene (deferred) Action wie Play/Auto-Advance dabei ist."""
import pytest

from rule_engine import ActionDef, Rule, RuleEngine


class ManualScheduler:
    """Sammelt eingeplante Aufrufe; run() spielt die Event-Loop nach."""

    def __init__(self):
        self.queue = []

    def __call__(self, fn):
        self.queue.append(fn)

    def run(self):
        while self.queue:
            self.queue.pop(0)()


@pytest.fixture
def engine(tmp_path):
    eng = RuleEngine(str(tmp_path))
    eng.set_context_provider(dict)
    yield eng
    eng.close()


def _rule(id, actions, trigger="t"):
    return Rule(id=id, name=id.upper(), active=True, trigger=trigger,
                conditions=[], actions=[ActionDef(a) for a in actions])


def _wire(engine, log, deferred=("adv", "play")):
    for name in ("adv", "play", "pitch", "loop"):
        engine.register_action(name, lambda p, n=name: log.append(n),
                               deferred=name in deferred)


def test_reihenfolge_mit_deferred(engine):
    """Fall B aus dem Test vom 20.12.: Pitch/Loop muessen NACH dem Laden laufen."""
    log, sched = [], ManualScheduler()
    engine.set_scheduler(sched)
    _wire(engine, log)
    engine.add_user_rule(_rule("u", ["adv", "pitch", "loop", "play"]))
    engine.fire_trigger("t")
    assert log == []                       # alles ab adv ist verschoben
    sched.run()
    assert log == ["adv", "pitch", "loop", "play"]
    assert engine._firing is False


def test_actions_vor_deferred_laufen_sofort(engine):
    log, sched = [], ManualScheduler()
    engine.set_scheduler(sched)
    _wire(engine, log)
    engine.add_user_rule(_rule("u", ["pitch", "adv", "loop"]))
    engine.fire_trigger("t")
    assert log == ["pitch"]
    sched.run()
    assert log == ["pitch", "adv", "loop"]


def test_ohne_scheduler_alles_sofort(engine):
    log = []
    _wire(engine, log)
    engine.add_user_rule(_rule("u", ["adv", "pitch", "play"]))
    engine.fire_trigger("t")
    assert log == ["adv", "pitch", "play"]


def test_folgetrigger_der_deferred_action_feuert(engine):
    """Das Laden in adv feuert song_changed: darf nicht verworfen werden."""
    log, sched = [], ManualScheduler()
    engine.set_scheduler(sched)
    engine.register_action("adv", lambda p: (log.append("adv"),
                                             engine.fire_trigger("changed")),
                           deferred=True)
    engine.register_action("on_changed", lambda p: log.append("on_changed"))
    engine.register_action("pitch", lambda p: log.append("pitch"))
    engine.add_user_rule(_rule("u", ["adv", "pitch"]))
    engine.add_user_rule(_rule("c", ["on_changed"], trigger="changed"))
    engine.fire_trigger("t")
    sched.run()
    assert log == ["adv", "on_changed", "pitch"]


def test_folgende_actions_bleiben_im_schleifenschutz(engine):
    """Nach der verschobenen Action laufen die restlichen wie im Trigger:
    ein Trigger aus ihnen heraus wird (wie bisher) nicht verschachtelt."""
    log, sched = [], ManualScheduler()
    engine.set_scheduler(sched)
    engine.register_action("adv", lambda p: log.append("adv"), deferred=True)
    engine.register_action("fire", lambda p: engine.fire_trigger("x"))
    engine.register_action("on_x", lambda p: log.append("on_x"))
    engine.add_user_rule(_rule("u", ["adv", "fire"]))
    engine.add_user_rule(_rule("x", ["on_x"], trigger="x"))
    engine.fire_trigger("t")
    sched.run()
    assert log == ["adv"]
    assert engine._firing is False


def test_zwei_deferred_hintereinander(engine):
    log, sched = [], ManualScheduler()
    engine.set_scheduler(sched)
    _wire(engine, log)
    engine.add_user_rule(_rule("u", ["adv", "pitch", "play", "loop"]))
    engine.fire_trigger("t")
    sched.run()
    assert log == ["adv", "pitch", "play", "loop"]


def test_manuell_gleiche_reihenfolge(engine):
    log, sched = [], ManualScheduler()
    engine.set_scheduler(sched)
    _wire(engine, log)
    engine.add_user_rule(_rule("u", ["adv", "pitch", "play"], trigger="manual"))
    engine.execute_rule_manual("u")
    sched.run()
    assert log == ["adv", "pitch", "play"]


def test_fehler_in_deferred_bricht_kette_nicht_ab(engine):
    log, sched = [], ManualScheduler()
    engine.set_scheduler(sched)

    def boom(p):
        raise RuntimeError("x")
    engine.register_action("adv", boom, deferred=True)
    engine.register_action("pitch", lambda p: log.append("pitch"))
    engine.add_user_rule(_rule("u", ["adv", "pitch"]))
    engine.fire_trigger("t")
    sched.run()
    assert log == ["pitch"]
    assert engine._firing is False


def test_register_ohne_deferred_hebt_kennzeichen_auf(engine):
    engine.register_action("a", lambda p: None, deferred=True)
    engine.register_action("a", lambda p: None)
    assert "a" not in engine._deferred_actions
