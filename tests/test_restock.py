import asyncio
import json
import time
from types import SimpleNamespace

import pytest

import config
import shop as shop_module
from config import build_account_config
from connection import AccountConnection, State
from logs_api import merged_events
from notify import DailyStats, Notifier
from shop import AutoRestock, ShopManager, restock_cycle, revive_ids_resolver


class FakeShop:
    awaiting_confirmation = False

    def __init__(self):
        self.buys = []

    def price(self, kind, item_id):
        return None

    def take_rejected(self, kind, item_id):
        return None

    def confirmed_since(self, kind, item_id, when):
        return False

    def warn(self, key, text):
        pass

    def clear_warning(self, key):
        pass

    async def buy(self, kind, item_id, qty):
        self.buys.append((kind, item_id, qty))
        return True


def _run(est, **kw):
    shop = FakeShop()
    r = AutoRestock("t", est, shop, kind="ball", get_ids=lambda: [3], **kw)
    asyncio.run(r.check_and_restock())
    return shop.buys


def test_buys_up_to_max_when_below_min():
    assert _run({"balls": {"3": 5}}, threshold=20, qty=100, max_qty=100) == [("ball", 3, 95)]


def test_without_max_buys_fixed_qty():
    assert _run({"balls": {"3": 5}}, threshold=20, qty=100) == [("ball", 3, 100)]


def test_no_buy_when_stock_at_or_above_min():
    assert _run({"balls": {"3": 20}}, threshold=20, qty=100, max_qty=100) == []


def test_max_is_read_live():
    shop = FakeShop()
    box = {"max": 50}
    r = AutoRestock("t", {"balls": {"3": 10}}, shop, kind="ball", get_ids=lambda: [3], threshold=20, qty=100,
                    max_qty=lambda: box["max"])
    asyncio.run(r.check_and_restock())
    assert shop.buys == [("ball", 3, 40)]


def test_revive_ids_default_and_from_game_choice():
    assert revive_ids_resolver({})() == [205]
    assert revive_ids_resolver({"automation": {"reviveIds": [206]}})() == [206]
    assert revive_ids_resolver({"automation": {"reviveIds": [999]}})() == [205]


def test_config_maps_new_options_with_defaults():
    cfg = config.build_account_config({"id": 1, "nick": "a", "token": "tok_" + "z" * 30, "device_id": "dev-12345678",
                                       "options": {"potion_restock_max": 200, "auto_revive_restock": True,
                                                   "revive_restock_threshold": 3, "revive_restock_max": 30}})
    assert cfg.potion_restock_max == 200 and cfg.ball_restock_max == 0
    assert cfg.auto_revive_restock is True and (cfg.revive_restock_threshold, cfg.revive_restock_max) == (3, 30)
    d = config.build_account_config({"id": 2, "nick": "b", "token": "tok_" + "y" * 30, "device_id": "dev-12345679"})
    assert d.auto_revive_restock is False


# ---------------------------------------------------------------- conta sem ouro para o lote inteiro
class FakeWs:
    def __init__(self):
        self.sent = []

    async def send(self, raw):
        self.sent.append(json.loads(raw))


def real_shop(estado):
    shop, ws = ShopManager("t", estado), FakeWs()
    shop.bind(ws)
    return shop, ws


def restocker(estado, shop, kind="item", item_id=203, threshold=10, target=100):
    return AutoRestock("t", estado, shop, kind=kind, get_ids=lambda: [item_id],
                       threshold=threshold, qty=target, max_qty=target)


def confirm(shop, nome, qtd, gasto):
    shop.handle_frame({"t": "batalha", "ev": [{"k": "compra", "nome": nome, "qtd": qtd, "gasto": gasto}]})


def bought(ws):
    return [(m["id"], m["qty"]) for m in ws.sent if m["t"] == "shop.buy"]


def fake_clock(monkeypatch):
    now = [1000.0]
    monkeypatch.setattr(shop_module, "time", SimpleNamespace(monotonic=lambda: now[0], time=time.time))
    return now


def test_buys_what_the_gold_allows_instead_of_the_whole_batch():
    estado = {"items": {}, "gold": 4000}                      # Hyper Potion custa 800: dá para 5, não para 100
    shop, ws = real_shop(estado)
    asyncio.run(restocker(estado, shop).check_and_restock())
    assert bought(ws) == [(203, 5)]


def test_without_gold_for_one_unit_it_sends_nothing_and_says_why_once():
    estado = {"items": {}, "gold": 300}
    shop, ws = real_shop(estado)
    r = restocker(estado, shop)
    asyncio.run(r.check_and_restock())
    asyncio.run(r.check_and_restock())
    assert bought(ws) == []
    assert len(shop.events) == 1
    text = shop.events[0]["text"]
    assert "Sem ouro" in text and "Hyper Potion" in text and "800" in text and "300" in text
    assert shop.alert == text


def test_buys_as_soon_as_the_gold_arrives_and_the_alert_goes_away():
    estado = {"items": {}, "gold": 300}
    shop, ws = real_shop(estado)
    r = restocker(estado, shop)
    asyncio.run(r.check_and_restock())
    estado["gold"] = 100_000
    asyncio.run(r.check_and_restock())
    assert bought(ws) == [(203, 100)] and shop.alert is None


def test_unconfirmed_purchase_is_retried_with_half_the_amount(monkeypatch):
    now = fake_clock(monkeypatch)
    estado = {"items": {}, "gold": 10}                        # Ultimate Potion: preço desconhecido
    shop, ws = real_shop(estado)
    r = restocker(estado, shop, item_id=204, target=40)
    for _ in range(3):
        asyncio.run(r.check_and_restock())
        now[0] += shop_module.BUY_CONFIRM_TIMEOUT_S + 1
    assert bought(ws) == [(204, 40), (204, 20), (204, 10)]


def test_learns_the_price_from_a_confirmed_purchase():
    estado = {"items": {}, "gold": 10_000}
    shop, _ = real_shop(estado)
    asyncio.run(shop.buy("item", 204, 5))
    confirm(shop, "Ultimate Potion", 5, 6000)
    assert shop.price("item", 204) == 1200


def test_after_a_confirmed_partial_purchase_it_buys_again_without_waiting_30s(monkeypatch):
    now = fake_clock(monkeypatch)
    estado = {"items": {}, "gold": 1600}
    shop, ws = real_shop(estado)
    r = restocker(estado, shop)
    asyncio.run(r.check_and_restock())
    confirm(shop, "Hyper Potion", 2, 1600)
    estado["gold"] = 800                                      # já gastou as 2 e matou mais um pouco
    now[0] += 3
    asyncio.run(r.check_and_restock())
    assert bought(ws) == [(203, 2), (203, 1)]


def test_manual_and_boss_purchases_are_also_limited_to_the_gold():
    estado = {"items": {}, "gold": 1300}
    shop, ws = real_shop(estado)
    assert asyncio.run(shop.buy("item", 205, 100))            # Revive custa 600
    assert bought(ws) == [(205, 2)]


def test_balls_are_still_checked_when_the_potion_is_short_of_gold():
    """A falta de ouro para a poção não pode deixar a conta sem bolas: a bola é conferida em todo ciclo."""
    estado = {"items": {}, "balls": {}, "gold": 700}
    shop, ws = real_shop(estado)
    balls = restocker(estado, shop, kind="ball", item_id=2)
    potion = restocker(estado, shop)
    assert asyncio.run(restock_cycle("t", [balls, potion])) is True
    got = bought(ws)
    assert got and all(item == 2 for item, _ in got)        # só a bola foi comprada; a poção continua sem ouro
    assert potion.short_of_gold is True


def test_potion_is_bought_before_balls():
    estado = {"items": {}, "balls": {}, "gold": 1_000_000}
    shop, ws = real_shop(estado)
    asyncio.run(restock_cycle("t", [restocker(estado, shop, kind="ball", item_id=2), restocker(estado, shop)]))
    assert bought(ws) == [(203, 100)]


def test_an_error_in_one_check_does_not_stop_the_others():
    estado = {"balls": {}, "gold": 1000}
    shop, ws = real_shop(estado)

    def boom():
        raise KeyError("activeId")

    broken = AutoRestock("t", estado, shop, kind="item", get_ids=boom, threshold=10, qty=100)
    assert asyncio.run(restock_cycle("t", [broken, restocker(estado, shop, kind="ball", item_id=2)])) is True
    assert bought(ws) == [(2, 50)]


def test_the_reason_shows_up_in_the_account_log():
    estado = {"items": {}, "gold": 0}
    shop, _ = real_shop(estado)
    asyncio.run(restocker(estado, shop).check_and_restock())
    conn = SimpleNamespace(shop=shop, acc=SimpleNamespace(index=3, nick="jedi"))
    [entry] = merged_events([conn], 10)
    assert entry["source"] == "Loja" and "Sem ouro" in entry["text"]


def test_supplies_are_bought_before_the_next_hunt_starts(tmp_path):
    cfg = build_account_config({"id": 1, "nick": "a", "token": "tok_" + "z" * 30, "device_id": "dev-12345678",
                                "options": {"potion_id": 203, "auto_ball_restock": False}})
    conn = AccountConnection(cfg, SimpleNamespace(), Notifier(""), DailyStats(path=str(tmp_path / "d.json")))
    conn.state, ws = State.ONLINE, FakeWs()
    conn.hunt._ws = ws
    conn.shop.bind(ws)
    conn.estado.update({"items": {}, "gold": 1_000_000})

    async def run():
        conn.queue_hunt("lapras")
        task = asyncio.create_task(conn._hunt_queue_loop())
        for _ in range(40):
            await asyncio.sleep(0.1)
            if any(m["t"] == "hunt.select" for m in ws.sent):
                break
        task.cancel()

    asyncio.run(run())
    assert [m["t"] for m in ws.sent][:2] == ["shop.buy", "hunt.select"]


def _max_revive(gold):
    sent = []

    class Ws:
        async def send(self, raw):
            sent.append(json.loads(raw))

    estado = {"gold": gold, "items": {"206": 0}}
    shop = ShopManager("t", estado)
    shop.bind(Ws())
    r = AutoRestock("t", estado, shop, kind="item", get_ids=lambda: [206], threshold=5, qty=20, max_qty=20)
    asyncio.run(r.check_and_restock())
    return [f["qty"] for f in sent], shop.alert


def test_max_revive_is_not_ordered_without_the_5000_gold_the_game_charges():
    # o jogo cobra 5.000 por Max Revive e ignora em silêncio um pedido que o ouro não paga
    qtys, alert = _max_revive(4_999)
    assert qtys == [] and "5.000" in alert


def test_max_revive_quantity_is_capped_by_what_the_gold_pays():
    qtys, _ = _max_revive(16_000)
    assert qtys == [3]
