from routes import RouteDecision, decide

STEPS = [
    {"id": 1, "level": 100, "slug": "onix", "done": False},
    {"id": 2, "level": 142, "slug": "pupitar", "done": False},
    {"id": 3, "level": 160, "slug": "tyranitar", "done": False},
]
HL = {"onix": 30, "pupitar": 120, "tyranitar": 200}


def test_none_below_first_level():
    assert decide(STEPS, 99, 300, HL).action == "none"


def test_switch_at_level():
    d = decide(STEPS, 100, 300, HL)
    assert (d.action, d.slug, d.step_id, d.skipped) == ("switch", "onix", 1, ())


def test_jump_goes_to_highest_and_skips_earlier():
    d = decide(STEPS, 150, 300, HL)
    assert (d.action, d.slug, d.step_id, d.skipped) == ("switch", "pupitar", 2, (1,))


def test_done_steps_ignored():
    steps = [{**STEPS[0], "done": True}, *STEPS[1:]]
    assert decide(steps, 100, 300, HL).action == "none"


def test_blocked_by_trainer_level():
    d = decide(STEPS, 170, 150, HL)
    assert d.action == "blocked" and d.step_id == 3 and "200" in d.reason


def test_blocked_unknown_slug():
    d = decide(STEPS, 100, 300, {"pupitar": 120})
    assert d.action == "blocked" and d.step_id == 1


def test_unknown_pokemon_level_is_none():
    assert decide(STEPS, None, 300, HL) == RouteDecision(action="none")
