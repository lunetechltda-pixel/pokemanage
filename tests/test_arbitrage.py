"""Arbitragem ouro → Gema: compra em ouro o que se revende por Gemas, com travas de segurança."""
import asyncio

import pytest

import arbitrage
from arbitrage import ArbitrageBot, normalize_config, rank
from test_market import H, env  # noqa: F401  (fixture: o painel com uma conta online, sem rede)


def item(iid, name, min_gold, min_orb, avg_gold=None, avg_orb=None, ads=3, units=9):
    return {"id": iid, "name": name, "icon": f"/i/{iid}.png", "category": "x", "ads": ads, "units": units,
            "minGold": min_gold, "minOrb": min_orb, "avgGold": avg_gold, "avgOrb": avg_orb}


# ---------------------------------------------------------------- ranking
def test_the_ranking_puts_the_cheapest_gem_first():
    rows = rank([item(1, "Fragmento de Chave", 11_000_000, 2), item(2, "Boss Token", 4_000_000, 1),
                 item(3, "Fragmento de Bicicleta", 9_000_000, 3)])
    assert [r["id"] for r in rows] == [3, 2, 1]                       # 3M, 4M, 5,5M de ouro por Gema
    assert [r["costPerGem"] for r in rows] == [3_000_000, 4_000_000, 5_500_000]


def test_items_missing_a_price_in_either_currency_are_left_out():
    rows = rank([item(1, "Só ouro", 100, None), item(2, "Só Gemas", None, 5), item(3, "Os dois", 100, 5)])
    assert [r["id"] for r in rows] == [3]


def test_a_decoy_gem_listing_is_not_a_real_offer():
    """Anúncio de 1 Gema num item que vale 200 (para vender a si mesmo) não pode virar o "mais lucrativo"."""
    rows = rank([item(1, "Isca", 1_000_000, 1, avg_orb=200), item(2, "Normal", 4_000_000, 2, avg_orb=2)])
    assert [r["id"] for r in rows] == [2]


def test_the_ranking_also_shows_the_cost_by_the_average_price():
    (row,) = rank([item(1, "Boss Token", 4_000_000, 1, avg_gold=4_400_000, avg_orb=2)])
    assert row["avgCostPerGem"] == 2_200_000


# ---------------------------------------------------------------- configuração
def good(**changes):
    cfg = {"on": True, "items": [70011], "maxCostPerGem": 5_500_000, "reserveGold": 1_000_000, "accounts": [1],
           "resell": {"mode": "floor_pct", "value": 100}, "maxQty": 5}
    cfg.update(changes)
    return cfg


def test_a_valid_config_is_kept_and_cleaned():
    cfg = normalize_config(good(items=[70011, 70011, 70013]))
    assert cfg["items"] == [70011, 70013] and cfg["maxCostPerGem"] == 5_500_000 and cfg["on"] is True


@pytest.mark.parametrize("changes,text", [
    ({"items": []}, "item"),
    ({"accounts": []}, "conta"),
    ({"maxCostPerGem": 0}, "teto"),
    ({"reserveGold": -1}, "reserva"),
    ({"resell": {"mode": "voando", "value": 1}}, "revenda"),
    ({"resell": {"mode": "floor_pct", "value": 500}}, "revenda"),
    ({"maxQty": 0}, "quantidade"),
])
def test_an_unsafe_config_is_refused_with_the_reason(changes, text):
    with pytest.raises(ValueError) as e:
        normalize_config(good(**changes))
    assert text in str(e.value).lower()


def test_turned_off_it_may_be_saved_unfinished():
    cfg = normalize_config({"on": False})
    assert cfg["on"] is False and cfg["items"] == []


# ---------------------------------------------------------------- o bot
class FakeMarket:
    def __init__(self, conn):
        self.conn = conn
        self.sent, self.bought, self.gold_lines, self.orb_lines = [], [], [], []
        self.mine = []
        self.avgs = {}

    async def medias(self):
        return {"medias": self.avgs}

    def server_now_ms(self):
        return 1_000

    async def meus(self):
        return {"linhas": self.mine}

    async def item(self, iid, moeda):
        return {"linhas": self.gold_lines if moeda == "gold" else self.orb_lines}

    async def comprar(self, lid, qtd, preco, moeda):
        assert moeda == "gold"                                        # Gemas nunca são gastas
        self.bought.append((lid, qtd, preco))
        self.conn.estado["gold"] -= qtd * preco
        items = self.conn.estado["items"]
        items["70011"] = items.get("70011", 0) + qtd
        return {"status": "comprado"}

    async def _send(self, frame, urgent=False):
        self.sent.append(frame)


class FakeConn:
    def __init__(self, gold=50_000_000, idx=1):
        self.acc = type("A", (), {"index": idx, "nick": "Ash"})()
        self.estado = {"gold": gold, "items": {}}
        self.can_send = True
        self.market = FakeMarket(self)


class FakeManager:
    def __init__(self, *conns):
        self.conns = {c.acc.index: c for c in conns}

    def get(self, i):
        return self.conns.get(i)


class FakeSvc:
    def __init__(self, items):
        self.items = items

    async def overview(self, force=False):
        return {"items": self.items}


def listing(lid, price, qty=3, seller="Outro"):
    return {"id": lid, "preco": price, "qtd": qty, "vendedor": seller, "estado": "aberto", "compravelEm": 0}


def make_bot(store, conn, items, cfg):
    bot = ArbitrageBot(FakeManager(conn), FakeSvc(items), store, pause_s=0.0, settle_s=0.05)
    store.set_setting("arbitrage", __import__("json").dumps(normalize_config(cfg)))
    return bot


def run(coro):
    return asyncio.run(coro)


def test_it_buys_with_gold_under_the_cap_and_lists_for_gems(store):
    conn = FakeConn()
    conn.market.gold_lines = [listing(9, 4_000_000)]
    conn.market.orb_lines = [listing(5, 1, seller="Outro")]
    bot = make_bot(store, conn, [item(70011, "Fragmento de Chave", 4_000_000, 1)], good(maxQty=2))
    result = run(bot.run_once())
    assert conn.market.bought == [(9, 2, 4_000_000)]                  # 2 unidades, no teto de quantidade
    (frame,) = conn.market.sent
    assert frame["t"] == "market.criar" and frame["moeda"] == "orb" and frame["qtd"] == 2 and frame["preco"] == 1
    assert result["bought"] == 2 and result["listed"] == 2


def test_it_never_buys_above_the_cost_per_gem_cap(store):
    conn = FakeConn()
    conn.market.gold_lines = [listing(9, 6_000_000)]                  # 6M por Gema: acima de 5,5M
    conn.market.orb_lines = [listing(5, 1)]
    bot = make_bot(store, conn, [item(70011, "Fragmento de Chave", 6_000_000, 1)], good())
    run(bot.run_once())
    assert conn.market.bought == [] and conn.market.sent == []


def test_it_keeps_the_gold_reserve_untouched(store):
    conn = FakeConn(gold=6_000_000)                                   # 6M - reserva de 1M = só 5M para gastar
    conn.market.gold_lines = [listing(9, 4_000_000, qty=5)]
    conn.market.orb_lines = [listing(5, 1)]
    bot = make_bot(store, conn, [item(70011, "Fragmento de Chave", 4_000_000, 1)], good(maxQty=5))
    run(bot.run_once())
    bought = sum(q for _, q, _ in conn.market.bought)
    assert bought == 0 or conn.estado["gold"] >= 1_000_000
    assert conn.estado["gold"] >= 1_000_000


def test_it_does_nothing_when_off_or_without_accounts_or_with_other_items(store):
    conn = FakeConn()
    conn.market.gold_lines = [listing(9, 4_000_000)]
    conn.market.orb_lines = [listing(5, 1)]
    rows = [item(70011, "Fragmento de Chave", 4_000_000, 1)]
    off = make_bot(store, conn, rows, {"on": False})
    assert run(off.run_once()) == {"bought": 0, "listed": 0}
    other = make_bot(store, conn, rows, good(items=[70013]))          # o item não está na lista permitida
    assert run(other.run_once()) == {"bought": 0, "listed": 0}
    assert conn.market.bought == []


def test_an_offline_account_is_skipped(store):
    conn = FakeConn()
    conn.can_send = False
    conn.market.gold_lines = [listing(9, 4_000_000)]
    bot = make_bot(store, conn, [item(70011, "Fragmento de Chave", 4_000_000, 1)], good())
    assert run(bot.run_once())["bought"] == 0


def test_the_resell_price_follows_the_percentage_of_the_gem_floor(store):
    conn = FakeConn()
    conn.market.gold_lines = [listing(9, 4_000_000)]
    conn.market.orb_lines = [listing(5, 100)]
    bot = make_bot(store, conn, [item(70011, "Fragmento de Chave", 4_000_000, 100)],
                   good(maxCostPerGem=100_000, maxQty=1, resell={"mode": "floor_pct", "value": 90}))
    run(bot.run_once())
    assert conn.market.sent[0]["preco"] == 90


def test_a_fixed_resell_price_is_used_as_given(store):
    conn = FakeConn()
    conn.market.gold_lines = [listing(9, 4_000_000)]
    conn.market.orb_lines = [listing(5, 100)]
    bot = make_bot(store, conn, [item(70011, "Fragmento de Chave", 4_000_000, 100)],
                   good(maxCostPerGem=100_000, maxQty=1, resell={"mode": "fixed", "value": 80}))
    run(bot.run_once())
    assert conn.market.sent[0]["preco"] == 80


def test_it_does_not_buy_when_the_listing_slots_are_full(store):
    conn = FakeConn()
    conn.market.mine = [{"id": i} for i in range(arbitrage.MAX_LISTINGS)]
    conn.market.gold_lines = [listing(9, 4_000_000)]
    conn.market.orb_lines = [listing(5, 1)]
    bot = make_bot(store, conn, [item(70011, "Fragmento de Chave", 4_000_000, 1)], good())
    run(bot.run_once())
    assert conn.market.bought == []                                   # sem vaga para revender, não compra


def test_its_own_listing_is_not_bought(store):
    conn = FakeConn()
    conn.market.gold_lines = [listing(9, 4_000_000, seller="Ash")]
    conn.market.orb_lines = [listing(5, 1)]
    bot = make_bot(store, conn, [item(70011, "Fragmento de Chave", 4_000_000, 1)], good())
    run(bot.run_once())
    assert conn.market.bought == []


def test_a_purchase_that_has_not_reached_the_bag_yet_is_listed_on_the_next_round(store):
    conn = FakeConn()
    conn.market.gold_lines = [listing(9, 4_000_000)]
    conn.market.orb_lines = [listing(5, 1)]
    real = conn.market.comprar

    async def slow(lid, qtd, preco, moeda):
        r = await real(lid, qtd, preco, moeda)
        conn.estado["items"]["70011"] -= qtd                          # o item ainda não chegou à mochila
        conn.late = qtd
        return r

    conn.market.comprar = slow
    bot = make_bot(store, conn, [item(70011, "Fragmento de Chave", 4_000_000, 1)], good(maxQty=1))
    first = run(bot.run_once())
    assert first["bought"] == 1 and first["listed"] == 0 and conn.market.sent == []
    conn.estado["items"]["70011"] = 1                                 # agora chegou
    conn.market.gold_lines = []                                       # e nada novo para comprar
    second = run(bot.run_once())
    assert second["listed"] == 1 and conn.market.sent[0]["qtd"] == 1


# ---------------------------------------------------------------- rotas do painel
def test_the_arbitrage_routes_need_login(env):
    assert env.get("/api/market/arbitrage").status_code == 401
    assert env.put("/api/market/arbitrage", json={"on": False}).status_code == 401


def test_the_panel_gets_the_ranking_the_config_and_the_accounts(env):
    async def overview(force=False):
        return {"items": [item(70011, "Fragmento de Chave", 11_000_000, 2), item(70012, "Boss Token", 4_000_000, 1)]}

    env.mgr.market.overview = overview
    j = env.get("/api/market/arbitrage", headers=H).json()
    assert [r["id"] for r in j["rows"]] == [70012, 70011]
    assert j["rows"][0]["costPerGem"] == 4_000_000
    assert j["config"]["on"] is False and j["log"] == []
    assert [a["id"] for a in j["accounts"]] == [1]


def test_saving_the_config_and_reading_it_back(env):
    body = good(accounts=[1])
    r = env.put("/api/market/arbitrage", json=body, headers=H)
    assert r.status_code == 200 and r.json()["config"]["on"] is True
    assert env.mgr.arbitrage.config()["maxCostPerGem"] == 5_500_000


def test_an_unsafe_config_is_refused_by_the_route(env):
    r = env.put("/api/market/arbitrage", json=good(items=[]), headers=H)
    assert r.status_code == 400 and "item" in r.json()["error"].lower()


def test_the_retired_boss_tokens_never_show_in_the_ranking(env):
    async def overview(force=False):
        return {"items": [item(70011, "Silver Boss Token", 4_000_000, 1), item(70012, "Boss Token", 4_000_000, 1)]}

    env.mgr.market.overview = overview
    # o overview real já os tira; aqui se garante que o ranking também não os reintroduz por engano
    ids = [r["id"] for r in env.get("/api/market/arbitrage", headers=H).json()["rows"]]
    assert 70011 not in ids


def test_it_does_not_relist_below_70_percent_of_the_gem_market(store):
    conn = FakeConn()
    conn.market.gold_lines = [listing(9, 4_000_000)]
    conn.market.orb_lines = [listing(5, 2)]                             # alguém despejando a 2 Gemas
    conn.market.avgs = {"70011": {"orb": {"media": 100}}}
    bot = make_bot(store, conn, [item(70011, "Fragmento de Chave", 4_000_000, 2)], good(maxQty=2, maxCostPerGem=5_000_000))
    result = run(bot.run_once())
    assert conn.market.sent == [] and result["listed"] == 0
    assert bot._pending                                                  # segue guardado para quando o preço voltar
