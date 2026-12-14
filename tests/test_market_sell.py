import asyncio
import json

import pytest

from market_sell import AutoSell, normalize_rule, price_for, reference_price


def rule(**kw):
    return normalize_rule({"itemId": 209, "strategy": "undercut", "value": 1, "reserve": 10, "minPrice": 0, **kw})


def test_price_undercut_uses_lowest_other_listing_minus_step():
    assert price_for(rule(value=5), lowest=1000, avg=None) == 995
    assert price_for(rule(value=1), lowest=None, avg=None) is None       # sem concorrente nem média: não chuta


def test_price_percent_of_average():
    assert price_for(rule(strategy="avg_pct", value=90), lowest=None, avg=2000) == 1800
    assert price_for(rule(strategy="avg_pct", value=90), lowest=None, avg=None) is None


def test_price_fixed():
    assert price_for(rule(strategy="fixed", value=1234), lowest=1, avg=1) == 1234


def test_floor_blocks_prices_below_minimum():
    assert price_for(rule(minPrice=1000), lowest=900, avg=None) is None      # abaixo do piso: não vende
    assert price_for(rule(strategy="fixed", value=500, minPrice=1000), lowest=None, avg=None) is None


def test_normalize_rejects_bad_input():
    for bad in ({"itemId": 0}, {"itemId": 5, "strategy": "x"}, {"itemId": 5, "strategy": "fixed", "value": 0},
                {"itemId": 5, "reserve": -1}, {"itemId": 5, "strategy": "avg_pct", "value": 1001}):
        with pytest.raises(ValueError):
            normalize_rule(bad)


class FakeMarket:
    def __init__(self, lowest=1000, avg=1200, mine=()):
        self.lowest, self.avg, self.mine, self.sent = lowest, avg, list(mine), []

    async def item(self, item_id, moeda):
        return {"linhas": [] if self.lowest is None else
                [{"id": 1, "preco": self.lowest, "qtd": 5, "vendedor": "Outro", "estado": "aberto"},
                 {"id": 2, "preco": 1, "qtd": 1, "vendedor": "ash", "estado": "aberto"}]}   # o meu não conta

    async def medias(self):
        return {"medias": {"209": {"gold": {"media": self.avg}}}}

    async def meus(self):
        return {"linhas": self.mine}

    async def _send(self, frame, urgent=False):
        self.sent.append(frame)


class Conn:
    def __init__(self, items, market):
        self.estado = {"items": items, "nick": "Ash"}
        self.market = market
        self.can_send = True
        self.acc = type("A", (), {"index": 1, "name": "Ash", "nick": "Ash"})()


class MemStore:
    def __init__(self):
        self.d = {}

    def get_setting(self, k):
        return self.d.get(k, "")

    def set_setting(self, k, v):
        self.d[k] = v


def make(items, market=None, **cfg):
    m = market or FakeMarket()
    conn = Conn(items, m)
    clock = {"t": 1000.0}
    s = AutoSell(conn, MemStore(), clock=lambda: clock["t"], pause_s=0)
    s.configure(on=cfg.pop("on", True), rules=cfg.pop("rules", [rule()]))
    return s, conn, m, clock


def run(s):
    return asyncio.run(s.run_once())


def test_lists_surplus_above_reserve_at_undercut_price():
    s, conn, m, _ = make({"209": 25})
    run(s)
    (f,) = m.sent
    assert f["t"] == "market.criar" and f["tipo"] == "item" and f["itemId"] == 209
    assert f["qtd"] == 15 and f["preco"] == 999 and f["moeda"] == "gold" and f["dias"] is None and f["dm"] is False


def test_nothing_when_stock_not_above_reserve():
    s, conn, m, _ = make({"209": 10})
    run(s)
    assert m.sent == []


def test_off_or_offline_sends_nothing():
    s, conn, m, _ = make({"209": 99}, on=False)
    run(s)
    s.configure(on=True, rules=[rule()])
    conn.can_send = False
    run(s)
    assert m.sent == []


def test_cooldown_prevents_repeat_listing():
    s, conn, m, clock = make({"209": 99})
    run(s)
    clock["t"] += 60
    run(s)
    assert len(m.sent) == 1
    clock["t"] += 3600
    run(s)
    assert len(m.sent) == 2


def test_skips_when_price_unknown_or_below_floor():
    s, conn, m, _ = make({"209": 99}, market=FakeMarket(lowest=None, avg=None))
    run(s)
    s2, _, m2, _ = make({"209": 99}, market=FakeMarket(lowest=500), rules=[rule(minPrice=1000)])
    run(s2)
    assert m.sent == [] and m2.sent == []
    assert any("piso" in e["text"] or "preço" in e["text"] for e in s2.events)


def test_does_not_list_when_listing_cap_reached():
    full = [{"id": i} for i in range(5)]
    s, conn, m, _ = make({"209": 99}, market=FakeMarket(mine=full))
    s.max_listings = 5
    run(s)
    assert m.sent == []


def test_config_roundtrip_and_validation():
    s, *_ = make({})
    assert s.config()["on"] is True and s.config()["rules"][0]["itemId"] == 209
    with pytest.raises(ValueError):
        s.configure(on=True, rules=[{"itemId": 0}])
    with pytest.raises(ValueError):
        s.configure(on=True, rules=[rule(), rule()])          # item repetido


# ------------------------------------------------------------ venda em Gemas
class GemMarket(FakeMarket):
    def __init__(self):
        super().__init__()
        self.asked = []

    async def item(self, item_id, moeda):
        self.asked.append(moeda)
        price = 40 if moeda == "orb" else 1000
        return {"linhas": [{"id": 1, "preco": price, "qtd": 5, "vendedor": "Outro", "estado": "aberto"}]}

    async def medias(self):
        return {"medias": {"209": {"gold": {"media": 1200}, "orb": {"media": 50}}}}


def test_gem_rule_prices_against_gem_listings_and_lists_in_gems():
    m = GemMarket()
    s, *_ = make({"209": 13}, market=m, rules=[rule(moeda="orb")])
    run(s)
    (f,) = m.sent
    assert (f["moeda"], f["preco"], f["qtd"]) == ("orb", 39, 3)
    assert m.asked == ["orb"]
    assert "Gemas" in s.events[-1]["text"]


def test_gem_rule_uses_the_gem_average():
    m = GemMarket()
    s, *_ = make({"209": 13}, market=m, rules=[rule(strategy="avg_pct", value=90, moeda="orb")])
    run(s)
    assert (m.sent[0]["preco"], m.sent[0]["moeda"]) == (45, "orb")


def test_rules_without_currency_stay_in_gold_and_bad_currency_is_rejected():
    assert rule()["moeda"] == "gold"
    with pytest.raises(ValueError):
        rule(moeda="diamante")


# ------------------------------------------------------------ trava de prejuízo (70% do mercado)
def test_reference_price_ignores_dumps_and_absurd_asks():
    assert reference_price(1000, 1200) == 1200        # o maior entre o anúncio e a média
    assert reference_price(200, 1000) == 1000         # alguém despejando barato não baixa a referência
    assert reference_price(99_999, 1000) == 1000      # anúncio absurdo de caro não vira "preço de mercado"
    assert reference_price(1400, 1000) == 1400
    assert reference_price(None, 1000) == 1000 and reference_price(500, None) == 500
    assert reference_price(None, None) is None


@pytest.mark.parametrize("bad", [rule(strategy="fixed", value=500), rule(strategy="avg_pct", value=60),
                                 rule(strategy="market_pct", value=50), rule(value=900)])
def test_a_sale_below_70_percent_of_the_market_is_not_listed(bad):
    s, conn, m, _ = make({"209": 99}, rules=[bad])          # mercado: anúncio 1000, média 1200
    run(s)
    assert m.sent == []
    (alert,) = s.sell_alerts()
    assert alert["itemId"] == 209 and alert["market"] == 1200 and alert["price"] < 0.7 * 1200
    assert alert["moeda"] == "gold" and alert["name"] and alert["strategy"] == bad["strategy"]
    assert "ALERTA DE PREJUÍZO" in s.events[-1]["text"]


def test_following_a_dumper_is_blocked_too():
    s, conn, m, _ = make({"209": 99}, market=FakeMarket(lowest=200, avg=1000))
    run(s)
    assert m.sent == [] and s.sell_alerts()[0]["price"] == 199


def test_at_70_percent_it_sells():
    s, conn, m, _ = make({"209": 99}, rules=[rule(strategy="fixed", value=840)])
    run(s)
    assert m.sent[0]["preco"] == 840 and s.sell_alerts() == []


def test_without_any_market_price_a_fixed_sale_waits_for_confirmation():
    s, conn, m, _ = make({"209": 99}, market=FakeMarket(lowest=None, avg=None), rules=[rule(strategy="fixed", value=50)])
    run(s)
    assert m.sent == [] and s.sell_alerts()[0]["market"] is None


def test_a_confirmed_sale_goes_through_until_the_market_moves_up():
    market = FakeMarket()
    s, conn, m, clock = make({"209": 99}, market=market, rules=[rule(strategy="fixed", value=500)])
    run(s)
    assert s.confirm(209, price=500, ref=1200, moeda="gold") is True
    assert s.sell_alerts() == [] and s.config()["rules"][0]["confirmed"] == {"price": 500, "ref": 1200}
    run(s)                                    # sem esperar os 30 min: a confirmação libera na hora
    assert m.sent[0]["preco"] == 500
    market.avg = 2000                         # o mercado subiu: aquela confirmação não vale mais
    clock["t"] += 3600
    run(s)
    assert len(m.sent) == 1 and s.sell_alerts()[0]["market"] == 2000


def test_changing_the_price_drops_the_old_confirmation():
    s, *_ = make({}, rules=[rule(strategy="fixed", value=500)])
    s.confirm(209, price=500, ref=1200, moeda="gold")
    saved = s.config()["rules"][0]
    s.configure(on=True, rules=[saved])
    assert "confirmed" in s.config()["rules"][0]
    s.configure(on=True, rules=[{**saved, "value": 100}])
    assert "confirmed" in s.config()["rules"][0]     # a confirmação viaja com a regra...
    s2, conn, m, _ = make({"209": 99}, rules=[{**saved, "value": 100}])
    run(s2)
    assert m.sent == []                              # ...mas não cobre um preço menor que o confirmado


def test_there_is_no_limit_of_80_items():
    s, *_ = make({})
    s.configure(on=True, rules=[rule(itemId=i) for i in range(1, 601)])
    assert len(s.config()["rules"]) == 600


def test_turning_the_sale_off_while_it_is_listing_stops_at_once():
    s, conn, m, _ = make({"209": 99, "210": 99}, rules=[rule(), rule(itemId=210)])
    original = m._send

    async def send_and_turn_off(frame, urgent=False):
        await original(frame, urgent)
        s.configure(on=False, rules=[rule(), rule(itemId=210)])

    m._send = send_and_turn_off
    run(s)
    assert len(m.sent) == 1


def test_fixing_the_rule_in_the_sale_profile_takes_effect_at_the_next_cycle():
    s, conn, m, _ = make({"209": 99}, rules=[rule(strategy="fixed", value=100)])
    run(s)
    s.store.set_setting("marketsell:1", json.dumps({"on": True, "rules": [rule(strategy="fixed", value=1100)]}))
    run(s)
    assert m.sent[0]["preco"] == 1100 and s.sell_alerts() == []
