"""Prey (caça diária com bônus): ler as cartelas, rolar, escolher e caçar com prioridade sobre a estratégia."""
import datetime as dt
import asyncio
import json

import pytest

from config import AccountConfig, Settings
from connection import AccountConnection, State
from hunt_control import HuntControl
from prey import PreyError, PreyManager, day_key, roll_cost

ACC = AccountConfig(index=1, nick="Ash", token="tok_" + "a" * 20, device_id="dev-12345678", proxy=None)
SET = Settings("wss://x.example", frozenset({4001}), [])
NOW_MS = 1_797_160_000_000        # um instante qualquer; o "dia" sai dele
DAY = day_key(NOW_MS)
HUNTS = [{"slug": "forte", "nome": "Forte", "nivel": 200, "especies": [{"pokeId": 25}]},
         {"slug": "fraca", "nome": "Fraca", "nivel": 20, "especies": [{"pokeId": 25}, {"pokeId": 16}]},
         {"slug": "outra", "nome": "Outra", "nivel": 10, "especies": [{"pokeId": 19}]}]


class Game:
    """Faz o papel do jogo: guarda o que o bot manda e responde como o servidor."""

    def __init__(self, conn, answers=True):
        self.conn, self.answers, self.sent = conn, answers, []

    async def send(self, raw):
        frame = json.loads(raw)
        self.sent.append(frame)
        if not self.answers:
            return
        cartelas = self.conn.estado["automation"]["prey"]["cartelas"]
        if frame["t"] == "prey.roletar":
            c = dict(cartelas[frame["cartela"]] or {"n": [0, 0, 0]})
            c.update(lista=[25, 16, 19], bonus="dano", est=3, pk=None)
            asyncio.get_running_loop().call_soon(
                self.conn._dispatch, {"t": "preyRoletou", "cartela": frame["cartela"], "categoria": frame["categoria"], "c": c})
        elif frame["t"] == "prey.escolher":
            c = {**cartelas[frame["cartela"]], "pk": frame["pk"]}
            asyncio.get_running_loop().call_soon(
                self.conn._dispatch, {"t": "preyEscolheu", "cartela": frame["cartela"], "c": c})


def make(store, cartela=None, *, level=100, answers=True, **estado):
    conn = AccountConnection(ACC, SET)
    conn.estado.update({"level": level, "gold": 5_000_000, "huntSlug": "outra", "noCentro": False,
                        "automation": {"prey": {"dia": DAY, "cartelas": [cartela, None]}}})
    conn.estado.update(estado)
    conn.hunts.extend(HUNTS)
    conn.market.clock_offset_ms = 0
    conn.market.server_now_ms = lambda: NOW_MS
    conn.control = HuntControl(conn, store)
    conn.prey = PreyManager(conn, store, timeout_s=0.3)
    game = Game(conn, answers)
    conn.hunt._ws = game
    conn.state = State.ONLINE
    return conn, game


def chosen(pk=25, **extra):
    return {"lista": [25, 16, 19], "pk": pk, "bonus": "dano", "est": 3, "n": [0, 0, 0], **extra}


def run(coro):
    return asyncio.run(coro)


def test_the_day_turns_three_hours_before_midnight_utc():
    # o cliente do jogo: chave = data UTC de (agora + 3 h)
    assert day_key(0) == "1970-01-01"
    assert day_key(21 * 3_600_000) == "1970-01-02"


def test_reroll_cost_doubles_each_time():
    assert [roll_cost(0), roll_cost(1), roll_cost(3)] == [1_000_000, 2_000_000, 8_000_000]


def test_the_card_names_its_regions_by_the_species_drawn_and_the_view_carries_the_bonus_table(store):
    from prey import PreyManager, BONUSES
    from maps import region_of_species
    assert region_of_species(252) == "hoenn" and region_of_species(387) == "sinnoh" and region_of_species(25) == "kanto"
    assert region_of_species(5000) is None and region_of_species("x") is None
    m = PreyManager.__new__(PreyManager)
    m.conn = type("C", (), {"hunts": [], "estado": {}})()
    view = PreyManager._card_view(m, {"lista": [387, 252, 253, 25], "pk": None, "bonus": "dano", "est": 3, "n": [0, 0, 0]})
    assert view["regions"] == ["Kanto", "Hoenn", "Sinnoh"]
    assert view["value"] == BONUSES["dano"][2]


def test_view_shows_the_card_the_hunt_and_the_reroll_prices(store):
    conn, _ = make(store, chosen(n=[0, 2, 0]))
    v = conn.prey.view()
    assert v["day"] == DAY and v["unlocked"] == 1
    card = v["cards"][0]
    assert card["pk"] == 25 and card["bonus"] == "dano" and card["stars"] == 3 and card["value"] == 30
    assert card["hunt"] == {"slug": "fraca", "name": "Fraca", "level": 20, "allowed": True, "area": "kanto"}
    assert card["rollCost"] == {"pokemon": 1_000_000, "bonus": 4_000_000, "estrelas": 1_000_000}
    assert [o["id"] for o in card["options"]] == [25, 16, 19]


def test_yesterdays_card_does_not_count(store):
    conn, _ = make(store, chosen())
    conn.estado["automation"]["prey"]["dia"] = "2000-01-01"
    assert conn.prey.view()["cards"][0] is None


def test_first_roll_is_free_and_updates_the_card(store):
    conn, game = make(store)
    run(conn.prey.roll(0, "tudo"))
    assert game.sent == [{"t": "prey.roletar", "cartela": 0, "categoria": "tudo", "dia": DAY, "n": 0}]
    assert conn.prey.view()["cards"][0]["bonus"] == "dano"


def test_paid_reroll_sends_how_many_were_done_and_checks_the_gold(store):
    conn, game = make(store, chosen(pk=None, n=[2, 0, 0]))
    run(conn.prey.roll(0, "pokemon"))
    assert game.sent[-1]["n"] == 2
    conn.estado["gold"] = 100
    with pytest.raises(PreyError, match="ouro"):
        run(conn.prey.roll(0, "bonus"))
    assert len(game.sent) == 1


@pytest.mark.parametrize("card,category,message", [
    (None, "bonus", "Role a cartela"), (chosen(), "tudo", "já foi rolada"), (chosen(), "cor", "inválido")])
def test_invalid_rolls_are_refused_before_sending(store, card, category, message):
    conn, game = make(store, card)
    with pytest.raises(PreyError, match=message):
        run(conn.prey.roll(0, category))
    assert game.sent == []


def test_the_second_card_needs_to_be_unlocked_in_the_game(store):
    conn, _ = make(store)
    with pytest.raises(PreyError, match="bloqueada"):
        run(conn.prey.roll(1, "tudo"))


def test_a_silent_game_is_reported(store):
    conn, _ = make(store, answers=False)
    with pytest.raises(PreyError, match="não respondeu"):
        run(conn.prey.roll(0, "tudo"))


def test_choosing_only_from_the_list(store):
    conn, game = make(store, chosen(pk=None))
    with pytest.raises(PreyError, match="lista"):
        run(conn.prey.choose(0, 150))
    run(conn.prey.choose(0, 16))
    assert game.sent[-1] == {"t": "prey.escolher", "cartela": 0, "dia": DAY, "pk": 16}
    assert conn.prey.view()["cards"][0]["pk"] == 16


def test_hunting_the_prey_queues_its_hunt_and_holds_the_account(store):
    conn, _ = make(store, chosen())
    conn.prey.start(0, back=True)
    assert conn.pending_hunt == "fraca" and conn.control.prey_on
    assert conn.queue_hunt("outra") is False          # o perfil de estratégia não tira a conta da Prey
    assert conn.prey.badge()["pk"] == 25


def test_hunting_needs_a_chosen_pokemon_and_a_hunt_within_the_level(store):
    conn, _ = make(store, chosen(pk=None))
    with pytest.raises(PreyError, match="Escolha o Pokémon"):
        conn.prey.start(0)
    conn, _ = make(store, chosen(), level=5)
    with pytest.raises(PreyError, match="nível"):
        conn.prey.start(0)


def test_if_something_takes_the_account_out_the_prey_hunt_is_asked_again(store):
    conn, _ = make(store, chosen())
    conn.prey.start(0)
    conn.pending_hunt = None
    conn.estado.update(huntSlug="outra")
    conn.prey.tick()
    assert conn.pending_hunt == "fraca"


def test_when_the_prey_changes_the_account_goes_back_to_the_strategy(store):
    conn, _ = make(store, chosen())
    conn.prey.start(0, back=True)
    conn.pending_hunt = None
    conn.estado.update(huntSlug="fraca")
    conn.estado["automation"]["prey"]["cartelas"][0] = chosen(pk=16)      # trocou a Prey no jogo
    conn.prey.tick()
    assert not conn.control.prey_on and conn.pending_hunt == "outra"      # a hunt de antes da Prey


def test_without_the_return_option_it_follows_the_new_prey(store):
    conn, _ = make(store, chosen())
    conn.prey.start(0, back=False)
    conn.pending_hunt = None
    conn.estado.update(huntSlug="fraca")
    conn.estado["automation"]["prey"]["cartelas"][0] = chosen(pk=19)
    conn.prey.tick()
    assert conn.control.prey_on and conn.pending_hunt == "outra"          # "outra" é a hunt do Pokémon 19


def test_the_day_ending_concludes_the_prey(store):
    conn, _ = make(store, chosen())
    conn.prey.start(0, back=False)
    conn.pending_hunt = None
    conn.estado.update(huntSlug="fraca")
    conn.estado["automation"]["prey"]["dia"] = "2000-01-01"
    conn.prey.tick()
    assert not conn.control.prey_on and conn.pending_hunt == "outra"


def test_stopping_by_hand_returns_to_the_hunt_from_before(store):
    conn, _ = make(store, chosen())
    conn.prey.start(0)
    conn.pending_hunt = None
    conn.estado.update(huntSlug="fraca")
    conn.prey.stop()
    assert not conn.control.prey_on and conn.pending_hunt == "outra"


def test_prey_hunting_works_with_the_hunt_profile_set_to_none_and_goes_idle_after(store):
    conn, _ = make(store, chosen(), huntSlug=None, noCentro=True)
    conn.control.set_off(True)
    conn.prey.start(0)
    assert conn.pending_hunt == "fraca" and conn.control.off       # o perfil segue "Nenhum"
    conn.pending_hunt = None
    conn.estado.update(huntSlug="fraca", noCentro=False)
    conn.prey.stop()
    assert conn.pending_hunt is None and conn.pending_center is True   # volta a ficar parada


def test_asking_to_hunt_the_prey_ends_the_manual_pause(store):
    conn, _ = make(store, chosen())
    conn.on_surrender()
    conn.prey.start(0)
    assert not conn.control.paused and conn.pending_hunt == "fraca"


def test_a_second_paid_reroll_is_refused_while_the_first_is_waiting(store):
    conn, game = make(store, chosen(pk=None), answers=False)

    async def twice():
        first = asyncio.create_task(conn.prey.roll(0, "bonus"))
        await asyncio.sleep(0)
        with pytest.raises(PreyError, match="Aguarde"):
            await conn.prey.roll(0, "bonus")
        with pytest.raises(PreyError):
            await first                         # o jogo não respondeu

    run(twice())
    assert len(game.sent) == 1


def test_the_view_says_when_the_cards_of_the_day_change():
    import prey as prey_module

    noon = dt.datetime(2026, 12, 13, 12, 0, tzinfo=dt.timezone.utc).timestamp() * 1000
    until = prey_module.next_reset_ms(noon)
    assert dt.datetime.fromtimestamp(until / 1000, dt.timezone.utc) == dt.datetime(2026, 12, 13, 21, 0, tzinfo=dt.timezone.utc)
    assert prey_module.day_key(until - 1) == "2026-12-13" and prey_module.day_key(until) == "2026-12-14"


# ---------------------------------------------------------------- agenda: Lançar, horários 18h→18h e prioridades
def at_cycle_minute(conn, minute):
    """Põe o relógio do jogo `minute` minutos depois do reset das 18:00 do ciclo de NOW_MS."""
    from prey import next_reset_ms
    start = next_reset_ms(NOW_MS) - 86_400_000
    conn.market.server_now_ms = lambda: int(start + minute * 60_000)


def test_launch_without_windows_hunts_now_and_cancel_lets_the_account_go(store):
    conn, _ = make(store, chosen())
    conn.prey.launch()
    assert conn.control.prey_on and conn.pending_hunt == "fraca" and conn.prey.schedule()["armed"]
    assert conn.prey.view()["schedule"]["armed"] is True and conn.prey.badge()["armed"] is True
    conn.prey.cancel()
    assert not conn.control.prey_on and not conn.prey.schedule()["armed"]


def test_launch_needs_a_chosen_pokemon(store):
    conn, _ = make(store, chosen(pk=None))
    with pytest.raises(PreyError, match="Escolha o Pokémon"):
        conn.prey.launch()
    assert not conn.prey.schedule()["armed"]


def test_windows_are_cleaned_sorted_and_must_not_overlap(store):
    conn, _ = make(store, chosen())
    conn.prey.configure_schedule([{"from": 600, "to": 700}, {"from": 60, "to": 120}], True, False)
    assert conn.prey.schedule()["windows"] == [{"from": 60, "to": 120}, {"from": 600, "to": 700}]
    for bad in ([{"from": 100, "to": 50}], [{"from": 0, "to": 100}, {"from": 90, "to": 200}], [{"from": 0, "to": 1500}], [{"from": "a", "to": 5}]):
        with pytest.raises(PreyError):
            conn.prey.configure_schedule(bad, True, False)


def test_scheduled_prey_starts_inside_a_window_and_stops_when_it_ends(store):
    conn, _ = make(store, chosen())
    conn.prey.configure_schedule([{"from": 120, "to": 240}], True, False)
    conn.prey.launch()
    assert not conn.control.prey_on                      # armada, mas fora do horário: nada ainda
    at_cycle_minute(conn, 130)
    conn.prey.tick()
    assert conn.control.prey_on and conn.pending_hunt == "fraca" and conn.control.prey["scheduled"]
    at_cycle_minute(conn, 250)
    conn.prey.tick()
    assert not conn.control.prey_on                      # acabou o horário: volta à estratégia
    at_cycle_minute(conn, 100)
    assert conn.prey.view()["schedule"]["inWindow"] is False
    at_cycle_minute(conn, 130)
    assert conn.prey.view()["schedule"]["inWindow"] is True


def test_an_unarmed_schedule_never_starts_the_prey(store):
    conn, _ = make(store, chosen())
    conn.prey.configure_schedule([{"from": 0, "to": 1440}], True, False)
    conn.prey.tick()
    assert not conn.control.prey_on


def test_scheduled_prey_does_not_override_a_manual_pause_or_the_tower(store):
    conn, _ = make(store, chosen())
    conn.prey.configure_schedule([{"from": 0, "to": 1440}], True, False)
    conn.prey.launch()
    conn.tower_busy = True
    conn.prey.tick()
    assert not conn.control.prey_on
    conn.tower_busy = False
    conn.prey.tick()
    assert conn.control.prey_on


def test_the_best_card_is_the_one_with_more_stars_unless_the_schedule_picks_one(store):
    conn, _ = make(store, chosen(est=2))
    conn.estado["automation"]["preyCartela2"] = 1
    conn.estado["automation"]["prey"]["cartelas"][1] = chosen(pk=19, est=5)
    assert conn.prey.pick_card() == 1
    conn.prey.configure_schedule([], True, False, card=0)
    assert conn.prey.pick_card() == 0


def test_top_catch_may_run_over_the_prey_only_when_the_rule_is_unchecked(store):
    conn, _ = make(store, chosen())
    conn.prey.start(0)
    conn.control.topcatch_on = True
    assert conn.control.blocker("topcatch") is not None           # padrão: a Prey tem prioridade (caixa marcada)
    conn.prey.configure_schedule([], False, False)
    assert conn.control.blocker("topcatch") is None               # caixa desmarcada: o Top Catch passa na frente
    conn.pending_hunt = None
    conn.estado.update(huntSlug="outra")
    conn.prey.tick()
    assert conn.pending_hunt is None                              # e a Prey espera a run acabar em vez de brigar
    conn.control.topcatch_on = False
    conn.prey.tick()
    assert conn.pending_hunt == "fraca"


# ---------------------------------------------------------------- cancelar de verdade e mapa da cartela
def test_cancel_disarms_so_the_schedule_does_not_bring_the_prey_back(store):
    conn, _ = make(store, chosen())
    conn.prey.launch()
    conn.prey.stop()
    conn.prey.tick()
    assert conn.control.prey_on                                    # só parar não bastava: a agenda religava
    conn.prey.cancel()
    conn.prey.tick()
    assert not conn.control.prey_on and not conn.control.prey["scheduled"]


def test_stopping_when_the_hunt_from_before_was_the_prey_goes_to_the_profile(store):
    conn, _ = make(store, chosen(), huntSlug="fraca")
    store.set_setting("profile_active:1", "7")
    store.set_setting("profiles_json", json.dumps([{"id": 7, "data": {"hunt": "outra"}}]))
    conn.prey.start(0)
    conn.pending_hunt = None
    conn.prey.stop()
    assert conn.pending_hunt == "outra"


def test_the_chosen_maps_filter_the_hunts_and_are_kept_with_the_prey(store):
    conn, _ = make(store, chosen(), level=300)
    conn.hunts[0]["regiao"], conn.hunts[1]["regiao"] = "johto", "kanto"
    conn.prey.set_area(0, ["johto", "hoenn"])
    card = conn.prey.view()["cards"][0]
    assert card["hunt"]["slug"] == "forte" and card["areas"] == ["johto", "hoenn"]
    conn.prey.start(0)
    assert conn.pending_hunt == "forte" and conn.control.prey["areas"] == {"0": ["johto", "hoenn"]}
    conn.pending_hunt = None
    conn.prey.stop()
    assert conn.prey.areas_of(0) == ["johto", "hoenn"]
    conn.prey.set_area(0, ["paldea", "hoenn"])                     # a espécie não está lá: vale a hunt padrão
    assert conn.prey.view()["cards"][0]["hunt"]["slug"] == "fraca"
    conn.prey.set_area(0, [])
    assert conn.prey.areas_of(0) == []


def test_picking_maps_needs_at_least_two_and_only_known_ones(store):
    conn, _ = make(store, chosen())
    with pytest.raises(PreyError, match="pelo menos 2"):
        conn.prey.set_area(0, ["kanto"])
    with pytest.raises(PreyError, match="Mapa"):
        conn.prey.set_area(0, ["kanto", "nárnia"])


def test_a_single_map_saved_by_an_older_version_still_applies(store):
    conn, _ = make(store, chosen(), level=300)
    conn.hunts[0]["regiao"], conn.hunts[1]["regiao"] = "johto", "kanto"
    conn.control.set_prey({**conn.control.prey, "areas": {"0": "johto"}})
    assert conn.prey.areas_of(0) == ["johto"]
    assert conn.prey.view()["cards"][0]["hunt"]["slug"] == "forte"


def test_the_option_of_going_back_is_kept_for_the_launch(store):
    conn, _ = make(store, chosen())
    conn.prey.configure_schedule([], True, False, back=False)
    conn.prey.launch()
    assert conn.control.prey["back"] is False and conn.prey.schedule()["back"] is False
    conn.prey.configure_schedule([], True, False, back=True)
    assert conn.control.prey["back"] is True                       # a caça em andamento também muda


def test_the_prey_offers_exactly_the_nine_regions_of_the_game_in_order(store):
    conn, _ = make(store, chosen())
    assert [m["label"] for m in conn.prey.view()["maps"]] == [
        "Kanto", "Johto", "Hoenn", "Sinnoh", "Unova", "Kalos", "Alola", "Galar", "Paldea"]
    with pytest.raises(PreyError, match="Mapa"):
        conn.prey.set_area(0, ["kanto", "outland"])
    conn.control.set_prey({**conn.control.prey, "areas": {"0": ["orre", "outland", "johto"]}})   # salvo por versão antiga
    assert conn.prey.areas_of(0) == ["johto"]
