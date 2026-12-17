import asyncio
import json
import random
import time

import pytest

from tower_raid import TowerRaid


class MemStore:
    def __init__(self):
        self.d = {}

    def get_setting(self, k):
        return self.d.get(k, "")

    def set_setting(self, k, v):
        self.d[k] = v


class Boss:
    def __init__(self):
        self.raid = None
        self.enrolled = 0
        self.asked = 0
        self.raid_at = 0

    def raid_now_ms(self):
        return NOW_MS

    async def enroll_raid(self):
        self.enrolled += 1

    async def request_raid(self, max_age=5.0):
        self.asked += 1


NOW_MS = 1_000_000


class Conn:
    def __init__(self, tokens=5):
        self.estado = {"items": {"70000": tokens}}
        self.sent = []
        self.can_send = True
        self.boss = Boss()
        self.tower_busy = False
        self.acc = type("A", (), {"index": 1, "name": "Ash"})()

        async def send(raw):
            self.sent.append(json.loads(raw))
        self.hunt = type("H", (), {"_ws": type("W", (), {"send": staticmethod(send)})()})()


def at(hour, minute=0):
    return time.mktime((2026, 12, 9, hour, minute, 0, 0, 0, -1))


def make(conn=None, now=None, **cfg):
    conn = conn or Conn()
    clock = {"t": now if now is not None else at(19)}
    tr = TowerRaid(conn, MemStore(), clock=lambda: clock["t"], rng=random.Random(1))
    if cfg:
        tr.configure(**cfg)
    return tr, conn, clock


def run(tr):
    return asyncio.run(tr.run_once())


def open_raid(conn, enrolled=False):
    conn.boss.raid = {"edicao": {"inscricoesDe": NOW_MS - 10, "inscricoesAte": NOW_MS + 10_000},
                      "eu": {"inscrito": enrolled}, "token": {"itemId": 70000, "qtd": 1}}


def info(**kw):
    return {"t": "torre", "info": {"rotacao": 1, "ligada": True, "usadaHoje": False, "ativa": False, "tokens": 5, **kw}}


def test_defaults_off_and_validation():
    tr, *_ = make()
    assert tr.config() == {"raid": False, "tower": False, "target": 10, "hour": 18, "minute": 0, "jitter": 20,
                           "keepRaidToken": True, "onShortage": "skip", "maxTokenPrice": 0,
                           "choices": {"chefe": ["cura"], "comum": ["dano"]}}
    with pytest.raises(ValueError):
        tr.configure(target=15)
    with pytest.raises(ValueError):
        tr.configure(hour=24)


def test_raid_enrolls_when_open_and_has_token():
    tr, conn, _ = make(raid=True)
    open_raid(conn)
    run(tr)
    assert conn.boss.enrolled == 1


@pytest.mark.parametrize("setup", ["off", "closed", "enrolled", "no_token"])
def test_raid_does_not_enroll(setup):
    tr, conn, _ = make(raid=setup != "off")
    open_raid(conn, enrolled=setup == "enrolled")
    if setup == "closed":
        conn.boss.raid["edicao"]["inscricoesAte"] = NOW_MS - 1
    if setup == "no_token":
        conn.estado["items"]["70000"] = 0
    run(tr)
    assert conn.boss.enrolled == 0


def test_tower_enters_after_start_time_with_cost_and_reserve():
    tr, conn, clock = make(tower=True, target=30, hour=18)
    clock["t"] = at(19)
    tr.handle_frame(info(tokens=5))
    run(tr)
    assert {"t": "torre.entrar", "alvo": 30} in conn.sent and conn.tower_busy


def test_tower_waits_before_start_hour_and_jitter():
    tr, conn, clock = make(tower=True, hour=18)
    tr.handle_frame(info())
    clock["t"] = at(17, 59)
    run(tr)
    clock["t"] = at(18, 0)       # no minuto exato ainda vale o atraso humano (sorteado de 0 a 20 min)
    run(tr)
    assert [m for m in conn.sent if m["t"] == "torre.entrar"] == [] or tr.jitter_s == 0


def test_tower_skips_when_used_active_or_closed():
    for kw in ({"usadaHoje": True}, {"ativa": True}, {"ligada": False}):
        tr, conn, _ = make(tower=True)
        tr.handle_frame(info(**kw))
        run(tr)
        assert not [m for m in conn.sent if m["t"] == "torre.entrar"], kw


def test_tower_keeps_a_token_for_raid_then_falls_back():
    tr, conn, _ = make(conn=Conn(tokens=1), tower=True, raid=True, target=10)   # custo 1; sobra 0 com a reserva do Raid
    tr.handle_frame(info(tokens=1))
    run(tr)
    assert not [m for m in conn.sent if m["t"] == "torre.entrar"]
    tr.configure(keepRaidToken=False)
    run(tr)
    assert [m for m in conn.sent if m["t"] == "torre.entrar"]


def test_tower_not_enough_tokens_for_target():
    tr, conn, _ = make(conn=Conn(tokens=2), tower=True, target=50, keepRaidToken=False)
    tr.handle_frame(info(tokens=2))
    run(tr)
    assert not [m for m in conn.sent if m["t"] == "torre.entrar"]


def test_does_not_enter_twice():
    tr, conn, clock = make(tower=True)
    tr.handle_frame(info())
    run(tr)
    clock["t"] += 30
    run(tr)
    assert len([m for m in conn.sent if m["t"] == "torre.entrar"]) == 1


def test_answers_floor_choice_with_defaults():
    tr, conn, _ = make(tower=True)
    tr.handle_frame({"t": "batalha", "ev": [{"k": "torreLimpo", "andar": 7, "escolha": {"ate": NOW_MS + 15000}}]})
    tr.handle_frame({"t": "batalha", "ev": [{"k": "torreLimpo", "andar": 10, "escolha": {"ate": NOW_MS + 30000}}]})
    asyncio.run(tr.answer_choices(delay=False))
    assert [m["opcao"] for m in conn.sent if m["t"] == "torre.escolher"] == ["dano", "cura"]


def test_tower_busy_clears_when_info_says_inactive_after_enter():
    tr, conn, clock = make(tower=True)
    tr.handle_frame(info())
    run(tr)
    assert conn.tower_busy
    clock["t"] += 60
    tr.handle_frame(info(ativa=False, usadaHoje=True))
    assert not conn.tower_busy


def test_tower_busy_failsafe_timeout():
    tr, conn, clock = make(tower=True)
    tr.handle_frame(info())
    run(tr)
    clock["t"] += 3 * 3600
    run(tr)
    assert not conn.tower_busy


# ------------------------------------------------------------ horário com minutos (a Torre reseta às 18:00)
def entered(conn):
    return [m["alvo"] for m in conn.sent if m["t"] == "torre.entrar"]


def test_tower_waits_for_the_exact_minute():
    tr, conn, clock = make(now=at(18, 19), tower=True, hour=18, minute=20, jitter=0)
    tr.handle_frame(info())
    run(tr)
    assert entered(conn) == []
    clock["t"] = at(18, 20)
    run(tr)
    assert entered(conn) == [10]


def test_tower_time_after_midnight_does_not_fire_right_after_the_reset():
    tr, conn, clock = make(now=at(18, 5), tower=True, hour=2, minute=30, jitter=0)
    tr.handle_frame(info())
    run(tr)                                       # 18:05: o dia da Torre acabou de começar; 02:30 ainda vem
    assert entered(conn) == []
    clock["t"] = at(2, 30) + 86400
    run(tr)
    assert entered(conn) == [10]


def test_tower_still_runs_after_midnight_when_the_app_was_closed_at_the_set_time():
    tr, conn, _ = make(now=at(1, 0), tower=True, hour=23, minute=33, jitter=0)
    tr.handle_frame(info())
    run(tr)
    assert entered(conn) == [10]


def test_tower_minute_and_jitter_are_validated():
    tr, *_ = make()
    for bad in ({"minute": 60}, {"minute": -1}, {"jitter": 21}, {"jitter": -1},
                {"onShortage": "x"}, {"maxTokenPrice": -1}):
        with pytest.raises(ValueError):
            tr.configure(**bad)
    with pytest.raises(ValueError):               # comprar sem teto de preço gastaria o ouro sem limite
        tr.configure(onShortage="buy", maxTokenPrice=0)


def test_schedule_tells_the_card_when_the_next_tower_is():
    tr, _, clock = make(now=at(19, 0), tower=True, hour=20, minute=15, jitter=0)
    tr.handle_frame(info(usadaHoje=False))
    assert tr.schedule() == {"state": "agendada", "at": int(at(20, 15) * 1000)}
    clock["t"] = at(21, 0)                        # passou da hora e ainda não entrou (sem token, app fechado...)
    assert tr.schedule() == {"state": "pendente", "at": int(at(20, 15) * 1000)}
    tr.handle_frame(info(usadaHoje=True))
    assert tr.schedule() == {"state": "feita", "at": int((at(20, 15) + 86400) * 1000)}


def test_schedule_is_off_when_the_tower_is_off():
    tr, *_ = make()
    assert tr.schedule() == {"state": "off", "at": None}


# ------------------------------------------------------------ plano B quando falta Boss Token
class Market:
    def __init__(self, conn, listings, result="comprado", deliver=True):
        self.conn, self.listings, self.result, self.deliver, self.bought = conn, listings, result, deliver, []

    async def item(self, item_id, moeda):
        assert (item_id, moeda) == (70000, "gold")          # nunca gasta Gemas
        return {"linhas": self.listings}

    async def comprar(self, listing_id, qtd, preco, moeda):
        self.bought.append((listing_id, qtd, preco, moeda))
        if self.result == "comprado" and self.deliver:
            self.conn.estado["items"]["70000"] += qtd
        return {"status": self.result, "detail": ""}


def listing(lid, price, qty=1, seller="Outro"):
    return {"id": lid, "preco": price, "qtd": qty, "vendedor": seller, "estado": "aberto"}


def shortage(tokens, listings=(), gold=100_000, **cfg):
    conn = Conn(tokens=tokens)
    conn.estado["gold"] = gold
    conn.acc.nick = "Ash"
    conn.market = Market(conn, list(listings))
    tr, conn, clock = make(conn=conn, tower=True, keepRaidToken=False, jitter=0, **cfg)
    tr.handle_frame(info(tokens=tokens))
    return tr, conn, clock


def test_shortage_max_enters_the_highest_floor_the_balance_pays():
    tr, conn, _ = shortage(2, target=30, onShortage="max")
    run(tr)
    assert entered(conn) == [20]


def test_shortage_max_with_no_token_at_all_does_nothing_and_says_so():
    tr, conn, _ = shortage(0, target=30, onShortage="max")
    run(tr)
    assert entered(conn) == []
    assert any("token" in e["text"].lower() for e in tr.events)


def test_shortage_skip_logs_only_once_a_day():
    tr, conn, clock = shortage(2, target=30)
    run(tr)
    clock["t"] += 60
    run(tr)
    assert entered(conn) == []
    assert len([e for e in tr.events if "Faltam" in e["text"]]) == 1


def test_shortage_buy_takes_the_cheapest_listing_then_enters_the_target():
    tr, conn, clock = shortage(2, [listing(1, 900), listing(2, 500)], target=30,
                               onShortage="buy", maxTokenPrice=1000)
    run(tr)
    assert conn.market.bought == [(2, 1, 500, "gold")]
    clock["t"] += 15
    run(tr)
    assert entered(conn) == [30]


def test_shortage_buy_combines_listings_until_it_has_enough():
    tr, conn, _ = shortage(0, [listing(1, 400), listing(2, 300), listing(3, 350, qty=5)], target=30,
                           onShortage="buy", maxTokenPrice=1000)
    run(tr)
    assert conn.market.bought == [(2, 1, 300, "gold"), (3, 2, 350, "gold")]


def test_shortage_buy_ignores_own_listings_and_respects_price_cap_and_gold():
    own = listing(1, 10, seller="ash")
    for listings, gold in (([own, listing(2, 2000)], 100_000), ([listing(3, 500)], 400)):
        tr, conn, _ = shortage(2, listings, gold=gold, target=30, onShortage="buy", maxTokenPrice=1000)
        run(tr)
        assert conn.market.bought == [] and entered(conn) == []
        assert any("comprar" in e["text"].lower() for e in tr.events)


def test_shortage_buy_does_not_buy_again_while_the_first_token_has_not_arrived():
    tr, conn, clock = shortage(2, [listing(1, 500, qty=9)], target=30, onShortage="buy", maxTokenPrice=1000)
    conn.market.deliver = False                    # o jogo confirmou, mas o estado ainda não chegou
    run(tr)
    clock["t"] += 400                              # já passou o intervalo entre tentativas de compra
    run(tr)
    assert len(conn.market.bought) == 1


def test_shortage_buy_waits_before_retrying_a_failed_purchase():
    tr, conn, clock = shortage(2, [listing(1, 500)], target=30, onShortage="buy", maxTokenPrice=1000)
    conn.market.result = "perdeu_sorteio"
    run(tr)
    clock["t"] += 30
    run(tr)
    assert len(conn.market.bought) == 1
    clock["t"] += 600
    run(tr)
    assert len(conn.market.bought) == 2


# ---------------------------------------------------------------- escolhas da Torre: só com a Torre ligada, só o que foi marcado
def clear(tr, andar, **escolha):
    tr.handle_frame({"t": "batalha", "ev": [{"k": "torreLimpo", "andar": andar, "escolha": {"ate": NOW_MS + 15000, **escolha}}]})


def sent_choices(conn):
    return [m["opcao"] for m in conn.sent if m["t"] == "torre.escolher"]


def test_tower_off_never_answers_a_floor_choice():
    """Com a Torre desligada o bot não escolhe nada, nem quando a pessoa joga a Torre à mão."""
    tr, conn, _ = make(raid=True, tower=False)
    clear(tr, 7)
    clear(tr, 10)
    asyncio.run(tr.answer_choices(delay=False))
    assert sent_choices(conn) == []


def test_choice_waiting_when_tower_was_off_is_not_sent_after_turning_on():
    tr, conn, _ = make(tower=False)
    clear(tr, 7)
    asyncio.run(tr.answer_choices(delay=False))
    tr.configure(tower=True)
    asyncio.run(tr.answer_choices(delay=False))
    assert sent_choices(conn) == []


def test_checked_options_decide_per_floor_type():
    tr, conn, _ = make(tower=True, choices={"chefe": ["dano"], "comum": ["cura"]})
    clear(tr, 7)
    clear(tr, 10)
    asyncio.run(tr.answer_choices(delay=False))
    assert sent_choices(conn) == ["cura", "dano"]


def test_nothing_checked_leaves_the_choice_to_the_game():
    tr, conn, _ = make(tower=True, choices={"chefe": [], "comum": []})
    clear(tr, 7)
    asyncio.run(tr.answer_choices(delay=False))
    assert sent_choices(conn) == []
    assert any("deixei o jogo escolher" in e["text"] for e in tr.events)


def test_options_offered_by_the_game_are_matched_by_priority():
    tr, conn, _ = make(tower=True, choices={"chefe": ["dano", "cura"], "comum": ["dano"]})
    clear(tr, 10, opcoes=["forca", "cura", "dano"])
    asyncio.run(tr.answer_choices(delay=False))
    assert sent_choices(conn) == ["dano"]


def test_none_of_the_checked_options_offered_sends_nothing():
    tr, conn, _ = make(tower=True, choices={"chefe": ["dano"], "comum": ["dano"]})
    clear(tr, 20, opcoes=[{"id": "forca"}, {"id": "cura"}])
    asyncio.run(tr.answer_choices(delay=False))
    assert sent_choices(conn) == []
    assert any("nenhuma das opções marcadas" in e["text"] for e in tr.events)


def test_offered_options_are_remembered_for_the_checklist():
    tr, conn, _ = make(tower=True)
    clear(tr, 10, opcoes=["forca", "cura", "dano"])
    ids = [o["id"] for o in tr.card()["options"]]
    assert ids[:2] == ["dano", "cura"] and "forca" in ids
    tr.configure(choices={"chefe": ["forca"], "comum": ["dano"]})            # opção aprendida pode ser marcada
    assert tr.config()["choices"]["chefe"] == ["forca"]


def test_choices_validation():
    tr, *_ = make()
    with pytest.raises(ValueError):
        tr.configure(choices={"chefe": ["nao-existe"], "comum": []})
    with pytest.raises(ValueError):
        tr.configure(choices={"chefe": "dano", "comum": []})
    with pytest.raises(ValueError):
        tr.configure(choices={"chefe": ["dano"]})
