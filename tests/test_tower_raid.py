import asyncio
import json
import random
import time

import pytest

import tower_boss
from tower_raid import TowerRaid


class MemStore:
    def __init__(self):
        self.d = {}

    def get_setting(self, k):
        return self.d.get(k, "")

    def set_setting(self, k, v):
        self.d[k] = v

    def get_flag(self, k):
        return False

    def set_flag(self, k, v):
        pass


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
        self.estado = {"items": {"70000": tokens}, "noCentro": True}   # a maioria dos testes já parte do Centro
        self.lock, self.queued = 0, []
        self.sent = []
        self.can_send = True
        self.boss = Boss()
        self.tower_busy = False
        self.acc = type("A", (), {"index": 1, "name": "Ash"})()

        async def send(raw):
            self.sent.append(json.loads(raw))
        async def go_to_center():
            self.sent.append({"t": "centro.ir"})
        self.hunt = type("H", (), {"_ws": type("W", (), {"send": staticmethod(send)})(),
                                   "go_to_center": staticmethod(go_to_center), "session": None})()

    def combat_lock_ms(self):
        return self.lock

    def queue_hunt(self, slug, source="auto"):
        self.queued.append(slug)
        return True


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
                           "choices": {"chefe": ["cura"], "comum": ["dano"]}, "smart": False, "targets": {},
                           "strategy": None, "floors": {}, "bossBlocks": {"10": tower_boss.DEFAULT_BOSS}, "boss": tower_boss.DEFAULT_BOSS}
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
    tr, conn, _ = make(tower=True, choices={"chefe": ["cura"], "comum": ["dano"]})
    clear(tr, 7)
    clear(tr, 10)
    asyncio.run(tr.answer_choices(delay=False))
    assert sent_choices(conn) == ["dano", "cura"]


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


# ---------------------------------------------------------------- Pokémon por tipo do andar, alvo da vantagem, Torre manual
def team_conn(active=1):
    conn = Conn()
    conn.estado.update({"level": 100, "activeId": active, "pokemons": [
        {"id": 1, "nome": "Typhlosion", "tipos": ["FIRE"], "hp": 100, "slot": 1, "level": 90, "poder": 900},
        {"id": 2, "nome": "Tyranitar", "tipos": ["ROCK", "DARK"], "hp": 100, "slot": 2, "level": 90, "poder": 800},
        {"id": 3, "nome": "Reserva", "tipos": ["BUG"], "hp": 100, "slot": None, "level": 90, "poder": 9999}]})
    return conn


def floor_event(andar, *enemy_types, kind="torreEntrou", **extra):
    return {"t": "batalha", "ev": [{"k": kind, "andar": andar, "inimigos": [{"nome": "x", "tipos": t} for t in enemy_types], **extra}]}


def lead_frames(conn):
    return [f["pokemonId"] for f in conn.sent if f["t"] == "team.active"]


def test_smart_lead_picks_the_team_pokemon_with_no_weakness_and_best_advantage():
    conn = team_conn(active=1)
    tr, conn, _ = make(conn, tower=True, smart=True)
    tr.handle_frame(floor_event(2, ["PSYCHIC"], ["PSYCHIC"]))
    assert conn.tower_busy
    asyncio.run(tr.adjust_lead())
    assert lead_frames(conn) == [2]                       # o Dark (imune a Psychic, x2 nele); o Bug fora da equipe nunca entra
    assert any("Tyranitar" in e["text"] and "sem fraqueza" in e["text"] for e in tr.events)


def test_smart_lead_is_off_by_default_and_asks_only_once_per_floor():
    tr, conn, _ = make(team_conn(), tower=True)
    tr.handle_frame(floor_event(2, ["PSYCHIC"]))
    asyncio.run(tr.adjust_lead())
    assert lead_frames(conn) == []
    tr.configure(smart=True)
    asyncio.run(tr.adjust_lead())
    asyncio.run(tr.adjust_lead())
    assert lead_frames(conn) == [2]


def test_smart_lead_goes_back_to_the_old_leader_when_the_tower_ends():
    tr, conn, clock = make(team_conn(active=1), tower=True, smart=True)
    tr.handle_frame(floor_event(2, ["PSYCHIC"]))
    asyncio.run(tr.adjust_lead())
    conn.estado["activeId"] = 2
    clock["t"] += 60
    tr.handle_frame(info(ativa=False))                     # a Torre acabou
    assert not conn.tower_busy
    asyncio.run(tr.adjust_lead())
    assert lead_frames(conn) == [2, 1]


def test_smart_lead_without_enemy_types_in_the_event_says_so_and_changes_nothing():
    tr, conn, _ = make(team_conn(), tower=True, smart=True)
    tr.handle_frame({"t": "batalha", "ev": [{"k": "torreEntrou", "andar": 1, "alvo": 10}]})
    asyncio.run(tr.adjust_lead())
    assert lead_frames(conn) == [] and any("não trouxe os tipos" in e["text"] for e in tr.events)


def test_enemy_types_can_come_with_the_next_floor_of_a_cleared_one():
    tr, *_ = make(tower=True, smart=True)
    tr.handle_frame(floor_event(1, kind="torreLimpo", proximo={"andar": 2, "inimigos": [{"tipos": ["psychic"]}]}))
    assert tr._floor == {"andar": 2, "enemies": [["PSYCHIC"]]}


def test_a_tower_started_in_the_game_window_holds_the_account():
    tr, conn, _ = make()
    tr.handle_frame(info(ativa=True))
    assert conn.tower_busy is True


def primed(conn, **cfg):
    tr, conn, clock = make(conn)
    tr._remember(["reviver", "aoe"])                     # opções que o jogo já ofereceu a esta conta
    tr.configure(tower=True, **cfg)
    return tr, conn, clock


def test_a_target_option_without_a_target_passes_to_the_next_one():
    tr, conn, _ = primed(team_conn(), choices={"chefe": ["reviver", "cura"], "comum": []})
    clear(tr, 10, opcoes=["reviver", "cura"])
    asyncio.run(tr.answer_choices(delay=False))
    assert conn.sent == [{"t": "torre.escolher", "opcao": "cura"}]    # o jogo exige o Pokémon no reviver


def test_target_goes_in_the_field_the_game_uses():
    tr, conn, _ = primed(team_conn(), choices={"chefe": ["reviver", "cura"], "comum": []}, targets={"reviver": 2})
    clear(tr, 10, opcoes=["reviver", "cura"])
    asyncio.run(tr.answer_choices(delay=False))
    assert conn.sent == [{"t": "torre.escolher", "opcao": "reviver", "pokemonId": 2}]


def test_a_target_option_without_a_target_is_skipped_and_the_game_decides_if_nothing_else_is_marked():
    tr, conn, _ = primed(team_conn(), choices={"chefe": ["reviver"], "comum": []})
    tr.learn_frame({"t": "torre.escolher", "opcao": "reviver", "pokemonId": 1})
    clear(tr, 10, opcoes=["reviver"])
    asyncio.run(tr.answer_choices(delay=False))
    assert conn.sent == [] and any("marque o Pokémon alvo" in e["text"] for e in tr.events)


def test_target_validation_and_learning_ignores_ids_that_are_not_pokemon_of_the_account():
    tr, *_ = primed(team_conn())
    with pytest.raises(ValueError):
        tr.configure(targets={"nao-existe": 2})
    with pytest.raises(ValueError):
        tr.configure(targets={"dano": "x"})
    tr.learn_frame({"t": "torre.escolher", "opcao": "aoe", "pokemonId": 999})
    assert tr.frames() == {"reviver": "pokemonId", "aoe": "pokemonId"}


# ---------------------------------------------------------------- chefe: prioridade por slot
def boss_conn(*hps):
    conn = Conn()
    conn.estado.update({"level": 100, "activeId": 1, "pokemons": [
        {"id": i + 1, "nome": f"P{i + 1}", "tipos": ["FIRE"], "hp": hp, "maxHp": 100, "slot": i, "level": 90, "poder": 900}
        for i, hp in enumerate(hps or (100, 100, 100))]})
    return conn


def boss_cfg(**patch):
    import tower_boss

    base = {**tower_boss.DEFAULT_BOSS, "on": True}
    base.update(patch)
    return {"boss": base}


def learn_all(tr):
    tr.learn_frame({"t": "torre.escolher", "opcao": "reviver", "pokemonId": 1})
    tr.learn_frame({"t": "torre.escolher", "opcao": "aoe3x3", "pokemonId": 1})


def boss_primed(conn, **boss):
    tr, conn, clock = make(conn)
    tr._remember(["reviver", "aoe3x3"])
    tr.configure(tower=True, **boss_cfg(**boss))
    learn_all(tr)
    tr.conn.sent.clear()
    return tr, conn, clock


OFFER = ["cura", "reviver", "aoe3x3"]


def test_boss_revives_the_first_dead_slot_in_the_chosen_order():
    tr, conn, _ = boss_primed(boss_conn(0, 0, 100), revive={"slots": [1, 2], "order": [2, 1, 3, 4, 5]})
    clear(tr, 10, opcoes=OFFER)
    asyncio.run(tr.answer_choices(delay=False))
    assert conn.sent == [{"t": "torre.escolher", "opcao": "reviver", "pokemonId": 2}]


def test_boss_heals_when_the_marked_slot_is_below_the_percentage_and_revive_has_nobody():
    tr, conn, _ = boss_primed(boss_conn(40, 100, 100), heal={"slots": [1], "pct": 50})
    clear(tr, 10, opcoes=OFFER)
    asyncio.run(tr.answer_choices(delay=False))
    assert conn.sent == [{"t": "torre.escolher", "opcao": "cura"}]


def test_boss_aoe_goes_one_pokemon_at_a_time_up_to_the_limit_then_heals():
    tr, conn, _ = boss_primed(boss_conn(100, 100, 100), order=["aoe", "curar", "reviver"],
                              aoe={"slots": [1, 2, 3], "order": [3, 1, 2, 4, 5], "limit": 2})
    for andar in (10, 20, 30):
        clear(tr, andar, opcoes=OFFER)
        asyncio.run(tr.answer_choices(delay=False))
    assert conn.sent == [{"t": "torre.escolher", "opcao": "aoe3x3", "pokemonId": 3},
                         {"t": "torre.escolher", "opcao": "aoe3x3", "pokemonId": 1},
                         {"t": "torre.escolher", "opcao": "cura"}]


def test_boss_target_without_a_known_format_falls_back_to_healing_and_says_so():
    tr, conn, _ = make(boss_conn(100, 100, 100))
    tr._remember(["aoe3x3"])
    tr.configure(tower=True, **boss_cfg(order=["aoe", "curar", "reviver"], aoe={"slots": [1], "order": [1, 2, 3, 4, 5], "limit": 5}))
    clear(tr, 10, opcoes=OFFER)
    asyncio.run(tr.answer_choices(delay=False))
    assert conn.sent == [{"t": "torre.escolher", "opcao": "cura"}]
    assert any("ainda não sei mandar o alvo" in e["text"] for e in tr.events)


def test_boss_game_refusal_tries_the_next_priority_then_heals():
    tr, conn, clock = boss_primed(boss_conn(100, 100, 100), order=["aoe", "curar", "reviver"],
                                  aoe={"slots": [1, 2], "order": [1, 2, 3, 4, 5], "limit": 5})
    clear(tr, 10, opcoes=OFFER)
    asyncio.run(tr.answer_choices(delay=False))
    tr.handle_frame({"t": "erro", "chave": "torre.escolher.invalida"})          # o 1 já tinha o buff
    asyncio.run(tr.answer_choices(delay=False))
    tr.handle_frame({"t": "erro", "chave": "torre.escolher.invalida"})
    asyncio.run(tr.answer_choices(delay=False))
    assert [(m["opcao"], m.get("pokemonId")) for m in conn.sent] == [("aoe3x3", 1), ("aoe3x3", 2), ("cura", None)]


def test_boss_modal_that_never_moves_falls_back_to_healing_after_the_time_limit():
    tr, conn, clock = boss_primed(boss_conn(100, 100, 100), order=["aoe", "curar", "reviver"],
                                  aoe={"slots": [1], "order": [1, 2, 3, 4, 5], "limit": 5})
    conn.tower_busy = True
    clear(tr, 10, opcoes=OFFER)
    asyncio.run(tr.answer_choices(delay=False))
    asyncio.run(tr._boss_timeout())
    assert len(conn.sent) == 1                                                  # ainda dentro do tempo
    clock["t"] += 10
    asyncio.run(tr._boss_timeout())
    assert conn.sent[-1] == {"t": "torre.escolher", "opcao": "cura"}


def test_boss_no_fallback_when_the_battle_went_on_after_the_choice():
    tr, conn, clock = boss_primed(boss_conn(100, 100, 100), order=["aoe", "curar", "reviver"],
                                  aoe={"slots": [1], "order": [1, 2, 3, 4, 5], "limit": 5})
    conn.tower_busy = True
    clear(tr, 10, opcoes=OFFER)
    asyncio.run(tr.answer_choices(delay=False))
    clock["t"] += 3
    tr.handle_frame({"t": "batalha", "ev": [{"k": "ataque"}]})                  # a Torre andou: a escolha valeu
    clock["t"] += 20
    asyncio.run(tr._boss_timeout())
    assert len(conn.sent) == 1


def test_boss_off_keeps_the_old_checklist_rule():
    tr, conn, _ = make(boss_conn(0, 100, 100), tower=True)
    clear(tr, 10)
    asyncio.run(tr.answer_choices(delay=False))
    assert sent_choices(conn) == ["cura"]


def test_boss_config_is_validated_and_saved_with_the_rest():
    tr, *_ = make(boss_conn(), tower=True)
    with pytest.raises(ValueError, match="1% a 100%"):
        tr.configure(boss={**boss_cfg()["boss"], "heal": {"slots": [1], "pct": 500}})
    tr.configure(**boss_cfg(heal={"slots": [2], "pct": 40}))
    assert tr.config()["boss"]["on"] and tr.config()["boss"]["heal"] == {"slots": [2], "pct": 40}


def test_tower_waits_while_the_prey_is_active_only_when_that_rule_is_checked():
    from hunt_control import HuntControl

    tr, conn, clock = make(tower=True, hour=18, jitter=0)
    store = tr.store
    conn.control = HuntControl(conn, store)
    conn.control.set_prey({"on": True, "card": 0, "pk": 25, "day": "x"})
    flags = {"noTower": False}
    conn.prey = type("P", (), {"schedule": staticmethod(lambda: flags)})()
    tr.handle_frame(info())
    clock["t"] = at(19)
    run(tr)
    assert [m for m in conn.sent if m["t"] == "torre.entrar"]            # sem a regra marcada a Torre entra por cima da Prey
    tr2, conn2, clock2 = make(tower=True, hour=18, jitter=0)
    conn2.control = HuntControl(conn2, tr2.store)
    conn2.control.set_prey({"on": True, "card": 0, "pk": 25, "day": "x"})
    conn2.prey = type("P", (), {"schedule": staticmethod(lambda: {"noTower": True})})()
    tr2.handle_frame(info())
    clock2["t"] = at(19)
    run(tr2)
    assert not [m for m in conn2.sent if m["t"] == "torre.entrar"]
    assert any("Torre adiada" in e["text"] for e in tr2.events)


def test_today_floors_are_counted_for_the_card_and_reset_with_the_tower_day():
    tr, _, clock = make(tower=True)
    assert tr.done_today() == 0
    clear(tr, 7)
    clear(tr, 30)
    clear(tr, 12)
    assert tr.done_today() == 30
    clock["t"] += 2 * 86400
    assert tr.done_today() == 0


# ------------------------------------------------------------ entrada: Centro Pokémon e confirmação do jogo
def hunting(**cfg):
    """Conta caçando (fora do Centro), na hora da Torre."""
    tr, conn, clock = make(tower=True, **cfg)
    conn.estado.update({"noCentro": False, "huntSlug": "shellder"})
    tr.handle_frame(info())
    return tr, conn, clock


def step(tr):
    return asyncio.run(tr.entry_step())


def test_goes_to_the_center_before_entering():
    tr, conn, _ = hunting()
    run(tr)
    assert [m["t"] for m in conn.sent if m["t"] != "torre.info"] == ["centro.ir"] and conn.tower_busy
    step(tr)
    assert not entered(conn)                      # o jogo ainda não disse que está no Centro
    conn.estado["noCentro"] = True
    step(tr)
    assert entered(conn) == [10]


def test_waits_for_combat_to_end_before_going_to_the_center():
    tr, conn, _ = hunting()
    conn.lock = 5000
    run(tr)
    assert [m["t"] for m in conn.sent if m["t"] != "torre.info"] == [] and not conn.tower_busy


def test_refused_entry_is_not_counted_as_done_and_is_retried():
    tr, conn, clock = make(tower=True)
    tr.handle_frame(info())
    run(tr)
    tr.handle_frame({"t": "erro", "chave": "torre.semToken"})
    assert not conn.tower_busy and tr.schedule()["state"] != "feita"
    assert "torre.semToken" in tr.events[-1]["text"]
    clock["t"] += 60
    run(tr)
    assert len(entered(conn)) == 1                # espera antes de tentar de novo
    clock["t"] += 300
    run(tr)
    assert len(entered(conn)) == 2


def test_entry_without_confirmation_times_out_and_goes_back_to_the_hunt():
    tr, conn, clock = hunting()
    run(tr)
    conn.estado["noCentro"] = True
    step(tr)
    clock["t"] += 120
    step(tr)
    assert not conn.tower_busy and tr.schedule()["state"] != "feita" and conn.queued[-1] == "shellder"
    assert "não confirmou" in tr.events[-1]["text"]


def test_only_a_confirmation_from_the_game_marks_the_day():
    tr, conn, clock = make(tower=True)
    tr.handle_frame(info())
    run(tr)
    assert tr.schedule()["state"] != "feita"
    tr.handle_frame({"t": "batalha", "ev": [{"k": "torreEntrou", "andar": 1}]})
    assert tr.schedule()["state"] == "andamento" and conn.tower_busy
    clock["t"] += 600
    tr.handle_frame(info(ativa=False, usadaHoje=True))
    assert not conn.tower_busy
    assert tr.schedule()["state"] == "feita"
    run(tr)
    assert len(entered(conn)) == 1


# ---------------------------------------------------------------- andar comum só tem ataque ou defesa
def test_common_floor_never_falls_back_to_heal_when_defense_is_wanted():
    tr, conn, _ = make(tower=True, strategy="defesa")
    clear(tr, 7, opcoes=["dano", "cura"])                    # o jogo listou e não veio defesa
    asyncio.run(tr.answer_choices(delay=False))
    assert sent_choices(conn) == []
    assert any("não ofereceu Defesa" in e["text"] and "O jogo mandou:" in e["text"] for e in tr.events)


def test_common_floor_never_sends_boss_options_even_if_checked():
    tr, conn, _ = make(tower=True, choices={"chefe": ["cura"], "comum": ["cura", "dano"]})
    clear(tr, 7)
    asyncio.run(tr.answer_choices(delay=False))
    assert sent_choices(conn) == ["dano"]


def test_defense_is_recognised_by_the_label_the_game_sends():
    tr, conn, _ = make(tower=True, strategy="defesa")
    clear(tr, 7, opcoes=[{"id": "a1", "nome": "+10% de dano"}, {"id": "b2", "nome": "-10% de dano recebido"}])
    asyncio.run(tr.answer_choices(delay=False))
    assert sent_choices(conn) == ["b2"]


def test_attack_is_not_confused_with_damage_taken():
    tr, conn, _ = make(tower=True, strategy="dano")
    clear(tr, 7, opcoes=[{"id": "b2", "desc": "-10% de dano recebido"}, {"id": "a1", "desc": "+10% de dano"}])
    asyncio.run(tr.answer_choices(delay=False))
    assert sent_choices(conn) == ["a1"]


def test_options_that_arrive_late_are_used():
    tr, conn, _ = make(tower=True, strategy="defesa")
    clear(tr, 7)
    clear(tr, 7, opcoes=["dano", "defesa"])                  # o mesmo andar, agora com a lista
    asyncio.run(tr.answer_choices(delay=False))
    assert sent_choices(conn) == ["defesa"]


def test_boss_floor_without_defense_still_heals():
    tr, conn, _ = make(tower=True, floors={"10": "defesa"})
    clear(tr, 10)
    asyncio.run(tr.answer_choices(delay=False))
    assert sent_choices(conn) == ["cura"]


def test_turning_the_tower_off_while_deciding_sends_nothing(monkeypatch):
    tr, conn, _ = make(tower=True)
    clear(tr, 7)

    async def turn_off(_seconds):
        tr.configure(tower=False)

    monkeypatch.setattr(asyncio, "sleep", turn_off)
    asyncio.run(tr.answer_choices())
    assert sent_choices(conn) == []


# ---------------------------------------------------------------- o que o jogo realmente manda: só {"tipo": ...}
def test_common_floor_with_only_the_type_sends_defense():
    tr, conn, _ = make(tower=True, strategy="defesa")
    clear(tr, 1, tipo="comum")
    asyncio.run(tr.answer_choices(delay=False))
    assert conn.sent == [{"t": "torre.escolher", "opcao": "defesa"}]


def test_boss_floor_ignores_the_common_floor_side():
    tr, conn, _ = make(tower=True, floors={"10": "dano"})
    clear(tr, 10, tipo="chefe")
    asyncio.run(tr.answer_choices(delay=False))
    assert sent_choices(conn) == ["cura"]


# ---------------------------------------------------------------- sair da Torre devolve o líder
def tower_end(tr, motivo="derrota", andar=8):
    tr.handle_frame({"t": "batalha", "ev": [{"k": "torreFim", "motivo": motivo, "andarMax": andar}]})


def enter(tr):
    tr.handle_frame({"t": "batalha", "ev": [{"k": "torreEntrou", "andar": 1, "alvo": 20}]})


def test_leader_is_restored_after_a_defeat_even_without_the_smart_swap():
    tr, conn, clock = make(team_conn(active=1), tower=True)
    enter(tr)
    conn.estado["activeId"] = 2                              # o próprio jogo pôs outro em campo
    tower_end(tr)
    assert not conn.tower_busy
    assert any("andar 8" in e["text"] and "derrota" in e["text"].lower() for e in tr.events)
    asyncio.run(tr.adjust_lead())
    assert lead_frames(conn) == [1]


def test_fainted_leader_is_kept_waiting_and_sent_after_healing():
    tr, conn, clock = make(team_conn(active=1), tower=True)
    enter(tr)
    conn.estado["activeId"] = 2
    conn.estado["pokemons"][0]["hp"], conn.estado["noCentro"] = 0, False
    tower_end(tr)
    asyncio.run(tr.adjust_lead())
    assert lead_frames(conn) == []
    assert any(m["t"] == "centro.ir" for m in conn.sent)
    conn.estado["pokemons"][0]["hp"] = 100
    clock["t"] += 30
    asyncio.run(tr.adjust_lead())
    assert lead_frames(conn) == [1]


def test_leader_changed_a_moment_after_the_end_is_still_restored():
    tr, conn, clock = make(team_conn(active=1), tower=True)
    enter(tr)
    tower_end(tr, "desistiu")
    asyncio.run(tr.adjust_lead())                            # ainda igual: não desiste cedo demais
    conn.estado["activeId"] = 2
    clock["t"] += 5
    asyncio.run(tr.adjust_lead())
    assert lead_frames(conn) == [1]


def test_saved_leader_survives_an_app_restart():
    tr, conn, clock = make(team_conn(active=1), tower=True)
    enter(tr)
    again = TowerRaid(conn, tr.store, clock=lambda: clock["t"])
    conn.estado["activeId"], conn.tower_busy = 2, False
    asyncio.run(again.adjust_lead())
    assert lead_frames(conn) == [1]
