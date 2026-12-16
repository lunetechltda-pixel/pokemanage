"""Venda em % pela média do período (24h, 3 dias, 7 dias), sem se deixar enganar por um anúncio a 2 de ouro."""
import asyncio
import time

import pytest

import market_stats as ms
from game_data import item_name
from market_sell import AutoSell, PERIODS, normalize_rule

NOW = time.time()
NOW_MS = int(NOW * 1000)
H = 3_600_000
ITEM = 209
NAME = item_name(ITEM)


def rule(**kw):
    return normalize_rule({"itemId": ITEM, "strategy": "market_pct", "value": 100, "reserve": 0, "minPrice": 0, **kw})


def put(store, rows, name=NAME, moeda="gold"):
    """rows: (id, horas atrás, preço total, quantidade)."""
    store.add_sales([(i, NOW_MS - int(h * H), "item", moeda, float(price), qty, name, None, 0, None, None, None)
                     for i, h, price, qty in rows])


# ------------------------------------------------------------ a média do período
def test_the_average_drops_sales_far_from_the_usual_price(store):
    put(store, [(1, 1, 1000, 1), (2, 2, 2020, 2), (3, 3, 990, 1), (4, 4, 1010, 1), (5, 5, 1000, 1), (6, 6, 1000, 1),
                (7, 7, 2, 1),                  # alguém comprou um anúncio de isca por 2
                (8, 8, 90_000, 1)])            # e outro pagou um absurdo
    got = ms.robust_average(store, NAME, "gold", 1, NOW_MS)
    assert got["avg"] == pytest.approx(7020 / 7)               # o total das 6 vendas normais pelas 7 unidades
    assert (got["sales"], got["dropped"]) == (6, 2)


def test_each_period_only_looks_at_its_own_window(store):
    put(store, [(i, i, 1000, 1) for i in range(1, 7)])                      # 6 vendas nas últimas 24 h
    put(store, [(10 + i, 30 + i, 800, 1) for i in range(4)])                # 4 vendas entre 30 e 33 h atrás
    put(store, [(20 + i, 24 * 5 + i, 700, 1) for i in range(4)])            # 4 vendas há 5 dias
    assert ms.robust_average(store, NAME, "gold", PERIODS["24h"], NOW_MS)["avg"] == pytest.approx(1000)
    assert ms.robust_average(store, NAME, "gold", PERIODS["3d"], NOW_MS)["avg"] == pytest.approx(920)
    assert ms.robust_average(store, NAME, "gold", PERIODS["7d"], NOW_MS)["avg"] == pytest.approx((6000 + 3200 + 2800) / 14)


def test_too_few_sales_give_no_average(store):
    put(store, [(i, i, 1000, 1) for i in range(1, 5)])
    assert ms.robust_average(store, NAME, "gold", 1, NOW_MS) is None
    assert ms.robust_average(store, "Outro Item", "gold", 1, NOW_MS) is None


def test_gold_and_gem_sales_are_never_mixed(store):
    put(store, [(i, i, 1000, 1) for i in range(1, 7)])
    put(store, [(100 + i, i, 40, 1) for i in range(1, 7)], moeda="orb")
    assert ms.robust_average(store, NAME, "orb", 1, NOW_MS)["avg"] == pytest.approx(40)
    assert ms.robust_average(store, NAME, "gold", 1, NOW_MS)["avg"] == pytest.approx(1000)


def test_the_table_gives_every_item_for_every_period(store):
    put(store, [(i, i, 1000, 1) for i in range(1, 7)])
    put(store, [(50 + i, 30 + i, 500, 1) for i in range(6)], name="Item Antigo")
    table = ms.robust_table(store, "gold", NOW_MS)
    assert set(table) == {"24h", "3d", "7d"}
    assert table["24h"][NAME.casefold()]["avg"] == pytest.approx(1000)
    assert "item antigo" not in table["24h"] and table["3d"]["item antigo"]["avg"] == pytest.approx(500)


# ------------------------------------------------------------ o período na regra
def test_a_percent_rule_always_has_a_period_and_the_default_is_a_week():
    assert rule()["period"] == "7d" and rule(strategy="avg_pct")["period"] == "7d"
    assert rule(period="24h")["period"] == "24h" and rule(period="3d")["period"] == "3d"
    with pytest.raises(ValueError):
        rule(period="30d")
    assert "period" not in rule(strategy="fixed", value=500) and "period" not in rule(strategy="undercut")


# ------------------------------------------------------------ vendendo
class Market:
    def __init__(self, lowest=2, avg=1200):
        self.lowest, self.avg, self.sent = lowest, avg, []

    async def item(self, item_id, moeda):
        return {"linhas": [] if self.lowest is None else
                [{"id": 1, "preco": self.lowest, "qtd": 1, "vendedor": "Isca", "estado": "aberto"}]}

    async def medias(self):
        return {"medias": {} if self.avg is None else {str(ITEM): {"gold": {"media": self.avg}}}}

    async def meus(self):
        return {"linhas": []}

    async def _send(self, frame, urgent=False):
        self.sent.append(frame)


def sell(store, market, **rule_kw):
    conn = type("C", (), {})()
    conn.estado, conn.market, conn.can_send = {"items": {str(ITEM): 10}}, market, True
    conn.acc = type("A", (), {"index": 1, "name": "Ash", "nick": "Ash"})()
    auto = AutoSell(conn, store, clock=lambda: NOW, pause_s=0)
    auto.configure(on=True, rules=[rule(**rule_kw)])
    asyncio.run(auto.run_once())
    return auto


USUAL = [(i, i, 1000, 1) for i in range(1, 7)]


def test_a_two_gold_bait_does_not_drag_the_price_down(store):
    put(store, USUAL)
    market = Market(lowest=2, avg=1200)
    sell(store, market, period="24h")
    assert [f["preco"] for f in market.sent] == [1000]      # nem os 2 do anúncio, nem os 1200 da média do jogo


def test_the_percentage_applies_over_the_average_of_the_period(store):
    put(store, USUAL)
    market = Market()
    sell(store, market, period="24h", value=90)
    assert market.sent[0]["preco"] == 900
    market2 = Market()
    sell(store, market2, strategy="avg_pct", value=110, period="24h")
    assert market2.sent[0]["preco"] == 1100


@pytest.mark.parametrize("period,expected", [("24h", 1000), ("3d", 920)])
def test_the_chosen_period_changes_the_base(store, period, expected):
    put(store, USUAL)
    put(store, [(10 + i, 30 + i, 800, 1) for i in range(4)])
    market = Market()
    sell(store, market, period=period)
    assert market.sent[0]["preco"] == expected


def test_without_enough_sales_it_uses_the_games_week_average_and_says_so(store):
    put(store, [(1, 1, 1000, 1), (2, 2, 1000, 1)])
    market = Market(lowest=2, avg=1200)
    auto = sell(store, market, period="24h")
    assert market.sent[0]["preco"] == 1200
    assert any("7 dias do jogo" in e["text"] for e in auto.events)


def test_without_any_average_it_does_not_follow_the_lowest_listing(store):
    market = Market(lowest=2, avg=None)
    auto = sell(store, market, period="24h")
    assert market.sent == [] and any("sem preço seguro" in e["text"] for e in auto.events)


def test_the_70_percent_guard_still_holds_over_the_period_average(store):
    put(store, USUAL)
    market = Market(lowest=2, avg=1200)
    auto = sell(store, market, period="24h", value=50)
    assert market.sent == []
    (alert,) = auto.sell_alerts()
    assert alert["market"] == 1000 and alert["price"] == 500
