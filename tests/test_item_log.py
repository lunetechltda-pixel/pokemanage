"""Histórico de itens da conta: dropou, anunciou, vendeu, voltou da loja, comprou."""
import asyncio

from drop_gate import HOLD_S
from item_log import ItemLog, sale_qty
from market_service import MarketService
from notify import Notifier
from test_routes_api import H, env  # noqa: F401  (fixture: 2 contas online, sem rede)

ITEMS = {70000: {"name": "Bronze Boss Token", "icon": "/i/b.png"}}


class Clock:
    def __init__(self):
        self.t = 100.0

    def __call__(self):
        return self.t


def wired(env):  # noqa: F811
    c, mgr, ids, store = env
    conn = mgr.get(ids[0])
    conn.itemlog = ItemLog(store, conn.acc.index)
    conn.itens_nossos = ITEMS
    conn.estado["items"] = {"70000": 5}
    conn.drops.reset(conn.estado, conn.itens_nossos)
    clock = Clock()
    conn.drop_gate.clock = clock
    return c, conn, store, clock


def kinds(store, conn):
    return [(r["kind"], r["qty"]) for r in reversed(store.item_log(conn.acc.index))]


def step(conn, **items):
    """Chega um estado novo do jogo, como o `_dispatch` faz."""
    conn.estado["items"] = {k.lstrip("i"): v for k, v in items.items()}
    conn.drops.update(conn.estado, conn.itens_nossos)
    conn._log_item_history()
    conn._log_refused()


def test_store_keeps_the_latest_lines_per_account_and_counts_open_listings(store):
    for _ in range(3):
        store.add_item_log(1, "anunciado", 70000, "Boss Token", 2, "x")
    store.add_item_log(1, "vendido", 70000, "Boss Token", 1, "x")
    store.add_item_log(2, "anunciado", 70000, "Boss Token", 9, "x")
    assert store.item_open_listed(1, 70000, 86400) == 5
    assert store.item_open_listed(2, 70000, 86400) == 9
    assert store.item_open_listed(1, 70001, 86400) == 0
    assert len(store.item_log(1)) == 4 and len(store.item_log(None)) == 5
    store.add_item_log(1, "anunciado", 70000, "Boss Token", 1, "velho", ts=1.0)   # antigo demais para contar
    assert store.item_open_listed(1, 70000, 86400) == 5


def test_a_drop_from_a_kill_is_logged_as_a_drop(env):  # noqa: F811
    c, conn, store, clock = wired(env)
    conn.drop_gate.credit([{"nome": "Boss Token", "qtd": 2}], now=clock.t)
    step(conn, i70000=7)
    assert kinds(store, conn) == [("drop", 2)]


def test_listing_then_return_without_selling_is_logged_in_order(env):  # noqa: F811
    c, conn, store, clock = wired(env)
    conn._on_listing(70000, 3, 48000, "gold")
    step(conn, i70000=2)                              # os 3 saíram do inventário
    step(conn, i70000=5)                              # voltaram: não vendeu
    clock.t += HOLD_S + 1
    step(conn, i70000=5)
    assert kinds(store, conn) == [("anunciado", 3), ("retornou", 3)]
    assert conn.drops.gained.get("bronze", 0) == 0    # e nada disso virou drop da sessão
    assert store.item_open_listed(conn.acc.index, 70000, 86400) == 0


def test_return_of_only_part_of_the_listing_and_the_rest_after_a_sale(env):  # noqa: F811
    c, conn, store, clock = wired(env)
    conn._on_listing(70000, 4, 100, "orb")
    conn.itemlog.record("vendido", 70000, "Bronze Boss Token", 1, "vendeu")
    step(conn, i70000=1)
    step(conn, i70000=4)                              # 3 voltaram
    clock.t += HOLD_S + 1
    step(conn, i70000=4)
    assert kinds(store, conn) == [("anunciado", 4), ("vendido", 1), ("retornou", 3)]


def test_an_increase_with_no_kill_and_no_listing_is_just_logged_not_counted(env):  # noqa: F811
    c, conn, store, clock = wired(env)
    step(conn, i70000=6)
    clock.t += HOLD_S + 1
    step(conn, i70000=6)
    assert kinds(store, conn) == [("outro", 1)]
    assert conn.drops.gained.get("bronze", 0) == 0


def test_an_increase_right_after_a_market_purchase_is_logged_as_bought(env):  # noqa: F811
    c, conn, store, clock = wired(env)
    conn._on_market_event({"k": "marketComprado", "descricao": "Boss Token"})
    step(conn, i70000=6)
    clock.t += HOLD_S + 1
    step(conn, i70000=6)
    assert kinds(store, conn) == [("comprado", 1)]
    assert conn.drops.gained.get("bronze", 0) == 0


def test_sale_quantity_comes_from_the_field_or_the_text():
    assert sale_qty({"qtd": 3}) == 3
    assert sale_qty({"descricao": "5× Boss Token"}) == 5
    assert sale_qty({"descricao": "Boss Token"}) == 1
    assert sale_qty({"qtd": 0, "descricao": "2x Boss Token"}) == 2


def test_sales_from_the_statement_are_logged_once_and_the_first_read_only_sets_the_start(env):  # noqa: F811
    c, conn, store, clock = wired(env)
    _, mgr, ids, _ = env
    svc = MarketService(mgr, store, Notifier(""))
    svc.online = lambda: [conn]
    lines = [{"tipo": "item", "em": 1000, "itemId": 70000, "descricao": "3× Bronze Boss Token", "bruto": 144000, "moeda": "gold"}]

    async def historico(mode, page, filters):
        return {"linhas": list(lines)}

    conn.market.historico = historico
    asyncio.run(svc.item_sales_sync())
    assert kinds(store, conn) == []                    # primeira leitura: só marca o ponto de partida
    lines.append({"tipo": "item", "em": 2000, "itemId": 70000, "descricao": "3× Bronze Boss Token", "bruto": 144000, "moeda": "gold"})
    lines.append({"tipo": "pokemon", "em": 2500, "descricao": "Pidgey", "bruto": 5, "moeda": "gold"})
    svc._item_sales_at = 0.0
    asyncio.run(svc.item_sales_sync())
    svc._item_sales_at = 0.0
    asyncio.run(svc.item_sales_sync())                 # de novo: nada repetido
    assert kinds(store, conn) == [("vendido", 3)]
    row = store.item_log(conn.acc.index)[0]
    assert row["ts"] == 2.0 and "144.000 Gold" in row["text"]


def test_the_api_lists_the_log_with_the_account_name(env):  # noqa: F811
    c, conn, store, clock = wired(env)
    conn._on_listing(70000, 1, 100, "gold")
    j = c.get(f"/api/item-log?account={conn.acc.index}", headers=H).json()
    assert [(e["kind"], e["qty"], e["nick"]) for e in j["entries"]] == [("anunciado", 1, conn.acc.nick)]
    assert j["labels"]["retornou"].startswith("Voltou da loja")
    assert c.get("/api/item-log?account=all", headers=H).json()["entries"]
    assert c.get("/api/item-log").status_code == 401
