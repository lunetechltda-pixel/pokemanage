"""Compra e devolução do Market não são drop: só conta o que o jogo avisou no abate."""
from drop_gate import CREDIT_TTL_S, HOLD_S, DropGate, Gains
from session_stats import SessionDrops, SessionItems

ITEMS = {70000: {"name": "Bronze Boss Token", "icon": "/i/b.png"}}


class Clock:
    def __init__(self):
        self.t = 100.0

    def __call__(self):
        return self.t


def est(**items):
    return {"items": {k.lstrip("i"): v for k, v in items.items()}}


def setup():
    clock = Clock()
    gate = DropGate(clock)
    d = SessionDrops(gate)
    d.reset(est(i70000=5), ITEMS)
    return clock, gate, d


def bronze(d):
    return {r["key"]: r["qty"] for r in d.rows()}["bronze"]


def test_a_market_purchase_is_not_a_drop():
    clock, gate, d = setup()
    assert d.update(est(i70000=13), ITEMS) is False       # comprou 8 no Market
    clock.t += HOLD_S + 1
    d.update(est(i70000=13), ITEMS)
    assert bronze(d) == 0


def test_a_kill_that_dropped_it_counts_even_with_the_shorter_name():
    clock, gate, d = setup()
    gate.credit([{"nome": "Boss Token"}])                 # o abate diz "Boss Token"; o inventário "Bronze Boss Token"
    assert d.update(est(i70000=6), ITEMS) is True
    assert bronze(d) == 1


def test_only_as_much_as_the_kill_announced_counts():
    clock, gate, d = setup()
    gate.credit([{"nome": "Boss Token", "qtd": 2}])
    d.update(est(i70000=15), ITEMS)                       # 2 do abate + 8 comprados
    clock.t += HOLD_S + 1
    d.update(est(i70000=15), ITEMS)
    assert bronze(d) == 2


def test_the_increase_may_arrive_just_before_the_kill_message():
    clock, gate, d = setup()
    assert d.update(est(i70000=6), ITEMS) is False        # ainda sem ficha: fica esperando
    clock.t += 1
    gate.credit([{"nome": "Boss Token"}])
    assert d.update(est(i70000=6), ITEMS) is True
    assert bronze(d) == 1


def test_an_old_credit_does_not_cover_a_later_purchase():
    clock, gate, d = setup()
    gate.credit([{"nome": "Boss Token"}])
    clock.t += CREDIT_TTL_S + 1
    d.update(est(i70000=6), ITEMS)
    clock.t += HOLD_S + 1
    d.update(est(i70000=6), ITEMS)
    assert bronze(d) == 0


def test_a_credit_for_another_item_does_not_cover_it():
    clock, gate, d = setup()
    gate.credit([{"nome": "Thunder Stone"}])
    d.update(est(i70000=6), ITEMS)
    clock.t += HOLD_S + 1
    d.update(est(i70000=6), ITEMS)
    assert bronze(d) == 0


def test_matches_by_item_id_when_the_game_sends_it():
    clock, gate, d = setup()
    gate.credit([{"itemId": 70000, "nome": "Algo Diferente"}])
    d.update(est(i70000=6), ITEMS)
    assert bronze(d) == 1


def test_each_counter_spends_its_own_credit():
    clock = Clock()
    gate = DropGate(clock)
    d, s = SessionDrops(gate), SessionItems(gate)
    d.reset(est(i70000=0), ITEMS)
    s.reset(est(i70000=0))
    gate.credit([{"nome": "Boss Token"}])
    d.update(est(i70000=1), ITEMS)
    s.update(est(i70000=1))
    assert bronze(d) == 1 and s.gained["boss"] == 1


def test_refusals_are_listed_so_the_log_can_say_why():
    clock = Clock()
    gate = DropGate(clock)
    g = Gains(gate, "x")
    g.add("bronze", 70000, "Bronze Boss Token", 3)
    clock.t += HOLD_S + 1
    assert g.settle() == {}
    assert g.refused == [("bronze", "Bronze Boss Token", 3)]
