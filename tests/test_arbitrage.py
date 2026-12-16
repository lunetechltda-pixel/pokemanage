"""Arbitragem sob demanda: compra em ouro só o que está DISPONÍVEL e revende em ouro, com lucro líquido (taxa da loja)."""
import asyncio
import json

import pytest

import arbitrage
from arbitrage import ArbitrageBot, detect_fee, net_profit, normalize_config, split_listings
from test_market import H, env  # noqa: F401  (fixture: o painel com uma conta online, sem rede)

NOW = 1_000_000          # hora do servidor nos testes (ms)


def listing(lid, price, qty=3, seller="Outro", wait=0, **kw):
    """`wait`: ms que ainda faltam para o anúncio poder ser comprado (a espera do jogo)."""
    return {"id": lid, "preco": price, "qtd": qty, "vendedor": seller, "estado": "aberto", "compravelEm": NOW + wait if wait else 0, **kw}


# ---------------------------------------------------------------- retidos x disponíveis
def test_available_and_retained_prices_are_told_apart():
    q = split_listings([listing(1, 900, wait=60_000), listing(2, 1000), listing(3, 1200, qty=4), listing(4, 800, wait=5_000)],
                       "Ash", NOW)
    assert q["available"] == {"price": 1000, "qty": 3}              # o menor preço do que se compra agora (1000 e 1200)
    assert q["retained"] == {"price": 800, "qty": 3}                # o menor das ordens ainda presas na espera do jogo
    same = split_listings([listing(1, 1000, qty=2), listing(2, 1000, qty=5), listing(3, 1100)], "Ash", NOW)
    assert same["available"] == {"price": 1000, "qty": 7}           # unidades no mesmo preço somam


def test_what_is_not_for_sale_does_not_count_as_either():
    q = split_listings([listing(1, 500, seller="Ash"), listing(2, 600, estado="vendido"), listing(3, 700, comprador="Fulano"),
                        listing(4, 0), {"id": 5, "preco": "x"}, listing(6, 900)], "ash", NOW)
    assert q["available"] == {"price": 900, "qty": 3} and q["retained"] is None
    assert split_listings([], "Ash", NOW) == {"available": None, "retained": None}


# ---------------------------------------------------------------- lucro líquido
def test_net_profit_takes_the_shop_fee_off_the_sale():
    p = net_profit(2500, 3000, 5)                                   # 3000 - 150 de taxa - 2500 = 350
    assert (p["fee"], p["net"], p["pct"], p["ok"]) == (150, 350, 14.0, True)


def test_a_margin_that_the_fee_eats_is_not_a_profit():
    assert net_profit(3000, 3100, 5)["ok"] is False and net_profit(3000, 3100, 5)["net"] == -55
    assert net_profit(2850, 3000, 5)["ok"] is False and net_profit(2850, 3000, 5)["net"] == 0      # zero também não vale
    assert net_profit(1, 1, 0)["ok"] is False


def test_the_fee_is_estimated_from_the_accounts_own_sales():
    rows = [{"bruto": 1000, "liquido": 950}, {"bruto": 2000, "liquido": 1900}, {"bruto": 500, "liquido": 475},
            {"bruto": 100, "liquido": 100}, {"bruto": 0, "liquido": 0}, {"bruto": "x"}, {}]
    assert detect_fee(rows) == 5.0
    assert detect_fee([{"bruto": 10}]) is None and detect_fee([]) is None


# ---------------------------------------------------------------- configuração
def deal(**kw):
    return {"itemId": 70011, "period": "24h", "buyUpTo": 4_000_000, "sellFor": 4_800_000, **kw}


def good(**changes):
    cfg = {"on": True, "accounts": [1], "reserveGold": 1_000_000, "maxQty": 5, "feePct": 5, "deals": [deal()]}
    cfg.update(changes)
    return cfg


def test_a_valid_config_is_kept_and_cleaned():
    cfg = normalize_config(good(deals=[deal(), deal(itemId=70012, period="7d")]))
    assert [d["itemId"] for d in cfg["deals"]] == [70011, 70012] and cfg["feePct"] == 5 and cfg["on"] is True
    assert cfg["deals"][1]["period"] == "7d"
    assert normalize_config(good(deals=[deal(), deal(buyUpTo=1, sellFor=9)]))["deals"][0]["buyUpTo"] == 4_000_000   # o mesmo item só uma vez


@pytest.mark.parametrize("changes,text", [
    ({"deals": []}, "arbitragem"),
    ({"accounts": []}, "conta"),
    ({"feePct": None}, "taxa"),
    ({"feePct": 80}, "taxa"),
    ({"reserveGold": -1}, "reserva"),
    ({"maxQty": 0}, "quantidade"),
    ({"deals": [deal(period="30d")]}, "período"),
    ({"deals": [deal(buyUpTo=0)]}, "comprar até"),
    ({"deals": [deal(sellFor=0)]}, "vender por"),
    ({"deals": [deal(buyUpTo=4_000_000, sellFor=4_100_000)]}, "lucro"),        # a taxa come a margem
    ({"deals": [deal(itemId=0)]}, "item"),
])
def test_an_unsafe_config_is_refused_with_the_reason(changes, text):
    with pytest.raises(ValueError) as e:
        normalize_config(good(**changes))
    assert text in str(e.value).lower()


def test_turned_off_it_may_be_saved_unfinished():
    cfg = normalize_config({"on": False, "deals": [deal(buyUpTo=5, sellFor=5)]})
    assert cfg["on"] is False and len(cfg["deals"]) == 1
    assert normalize_config({"on": False})["deals"] == []


# ---------------------------------------------------------------- o bot
class FakeMarket:
    def __init__(self, conn):
        self.conn = conn
        self.sent, self.bought, self.lines = [], [], []
        self.mine = []
        self.avgs = {}

    async def medias(self):
        return {"medias": self.avgs}

    def server_now_ms(self):
        return NOW

    async def meus(self):
        return {"linhas": self.mine}

    async def item(self, iid, moeda):
        assert moeda == "gold"                                        # só olha e compra em ouro
        return {"linhas": self.lines}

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


def make_bot(store, conn, cfg):
    bot = ArbitrageBot(FakeManager(conn), None, store, pause_s=0.0, settle_s=0.05)
    store.set_setting("arbitrage", json.dumps(normalize_config(cfg)))
    return bot


def run(coro):
    return asyncio.run(coro)


def test_it_buys_what_is_available_and_lists_it_in_gold_at_the_sell_price(store):
    conn = FakeConn()
    conn.market.lines = [listing(9, 4_000_000)]
    bot = make_bot(store, conn, good(maxQty=2))
    result = run(bot.run_once())
    assert conn.market.bought == [(9, 2, 4_000_000)]                  # 2 unidades, no limite de quantidade
    (frame,) = conn.market.sent
    assert frame["t"] == "market.criar" and frame["moeda"] == "gold" and frame["qtd"] == 2 and frame["preco"] == 4_800_000
    assert result == {"bought": 2, "listed": 2}


def test_it_never_goes_after_a_retained_order_even_when_it_is_cheaper(store):
    conn = FakeConn()
    conn.market.lines = [listing(8, 3_000_000, wait=60_000)]          # barata, mas presa na espera
    bot = make_bot(store, conn, good())
    assert run(bot.run_once()) == {"bought": 0, "listed": 0}
    assert conn.market.bought == []
    conn.market.lines = [listing(8, 3_000_000, wait=60_000), listing(9, 3_900_000)]
    run(bot.run_once())
    assert conn.market.bought[0][0] == 9                              # comprou a disponível, não a retida


def test_it_never_buys_above_the_buy_limit(store):
    conn = FakeConn()
    conn.market.lines = [listing(9, 4_000_001)]
    bot = make_bot(store, conn, good())
    run(bot.run_once())
    assert conn.market.bought == [] and conn.market.sent == []


def test_it_keeps_the_gold_reserve_untouched(store):
    conn = FakeConn(gold=6_000_000)                                   # 6M - reserva de 1M = só 5M para gastar
    conn.market.lines = [listing(9, 4_000_000, qty=5)]
    bot = make_bot(store, conn, good(maxQty=5))
    run(bot.run_once())
    assert sum(q for _, q, _ in conn.market.bought) == 1 and conn.estado["gold"] >= 1_000_000


def test_it_does_nothing_when_off_or_without_accounts(store):
    conn = FakeConn()
    conn.market.lines = [listing(9, 4_000_000)]
    off = make_bot(store, conn, {"on": False, "deals": [deal()]})
    assert run(off.run_once()) == {"bought": 0, "listed": 0}
    assert conn.market.bought == []


def test_an_offline_account_is_skipped(store):
    conn = FakeConn()
    conn.can_send = False
    conn.market.lines = [listing(9, 4_000_000)]
    assert run(make_bot(store, conn, good()).run_once())["bought"] == 0


def test_it_does_not_buy_when_the_listing_slots_are_full(store):
    conn = FakeConn()
    conn.market.mine = [{"id": i} for i in range(arbitrage.MAX_LISTINGS)]
    conn.market.lines = [listing(9, 4_000_000)]
    run(make_bot(store, conn, good()).run_once())
    assert conn.market.bought == []                                   # sem vaga para revender, não compra


def test_its_own_listing_is_not_bought(store):
    conn = FakeConn()
    conn.market.lines = [listing(9, 4_000_000, seller="Ash")]
    run(make_bot(store, conn, good()).run_once())
    assert conn.market.bought == []


def test_a_purchase_that_has_not_reached_the_bag_yet_is_listed_on_the_next_round(store):
    conn = FakeConn()
    conn.market.lines = [listing(9, 4_000_000)]
    real = conn.market.comprar

    async def slow(lid, qtd, preco, moeda):
        r = await real(lid, qtd, preco, moeda)
        conn.estado["items"]["70011"] -= qtd                          # o item ainda não chegou à mochila
        return r

    conn.market.comprar = slow
    bot = make_bot(store, conn, good(maxQty=1))
    first = run(bot.run_once())
    assert first["bought"] == 1 and first["listed"] == 0 and conn.market.sent == []
    conn.estado["items"]["70011"] = 1                                 # agora chegou
    conn.market.lines = [listing(5, 5_000_000)]                       # e nada novo para comprar (acima do teto)
    second = run(bot.run_once())
    assert second["listed"] == 1 and conn.market.sent[0]["qtd"] == 1


def test_it_does_not_relist_below_70_percent_of_the_market(store):
    conn = FakeConn()
    conn.market.lines = [listing(9, 4_000_000)]
    conn.market.avgs = {"70011": {"gold": {"media": 9_000_000}}}      # o mercado vale 9M: vender a 4,8M é menos de 70%
    bot = make_bot(store, conn, good(maxQty=2))
    result = run(bot.run_once())
    assert conn.market.sent == [] and result["listed"] == 0
    assert bot._pending                                               # segue guardado até o preço voltar
    assert any("ALERTA" in e["text"] for e in bot.events)


def test_the_log_says_the_net_profit_it_expects(store):
    conn = FakeConn()
    conn.market.lines = [listing(9, 4_000_000)]
    bot = make_bot(store, conn, good(maxQty=1))
    run(bot.run_once())
    assert any("lucro líquido" in e["text"].lower() and "560.000" in e["text"] for e in bot.events)   # 4,8M - 240k de taxa - 4M


# ---------------------------------------------------------------- rotas do painel
def test_the_arbitrage_routes_need_login(env):
    assert env.get("/api/market/arbitrage").status_code == 401
    assert env.put("/api/market/arbitrage", json={"on": False}).status_code == 401
    assert env.get("/api/market/arbitrage/quote?itemId=1&period=24h").status_code == 401


def test_saving_the_config_and_reading_it_back(env):
    r = env.put("/api/market/arbitrage", json=good(accounts=[1]), headers=H)
    assert r.status_code == 200 and r.json()["config"]["on"] is True
    assert env.mgr.arbitrage.config()["deals"][0]["sellFor"] == 4_800_000


def test_an_unsafe_config_is_refused_by_the_route(env):
    r = env.put("/api/market/arbitrage", json=good(deals=[]), headers=H)
    assert r.status_code == 400 and "arbitragem" in r.json()["error"].lower()


def test_the_panel_gets_the_config_the_accounts_and_the_catalog(env):
    async def overview(force=False):
        return {"ts": 1, "items": [{"id": 70011, "name": "Fragmento de Chave", "icon": "/i.png", "minGold": 4_000_000},
                                   {"id": 70012, "name": "Silver Boss Token", "icon": None, "minGold": 5}]}

    env.mgr.market.overview = overview
    j = env.get("/api/market/arbitrage", headers=H).json()
    assert j["config"]["on"] is False and j["log"] == [] and [a["id"] for a in j["accounts"]] == [1]
    assert j["catalog"][0]["id"] == 70011 and "detectedFee" in j
    assert all(c["id"] != 70012 for c in j["catalog"])                    # item aposentado fica de fora


def test_the_quote_route_shows_retained_and_available_side_by_side(env):
    async def item_listings(item_id, moeda, account_id=None):
        return {"now": NOW, "listings": [listing(1, 900, wait=60_000), listing(2, 1000)], "item": {}}

    env.mgr.market.item_listings = item_listings
    j = env.get("/api/market/arbitrage/quote?itemId=70011&period=24h", headers=H).json()
    assert j["available"] == {"price": 1000, "qty": 3} and j["retained"] == {"price": 900, "qty": 3}
    assert j["period"] == "24h" and "avg" in j
    assert env.get("/api/market/arbitrage/quote?itemId=70011&period=30d", headers=H).status_code == 400
