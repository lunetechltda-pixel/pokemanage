"""Guarda do principal: o jogo troca o líder quando ele desmaia; a guarda devolve o posto, e só a quem a pessoa definiu."""
import json

import pytest

from lead_guard import MAX_TRIES, RETRY_S, SETTLE_S, LeadGuard
from test_actions_api import H, env  # noqa: F401  (fixture: 1 conta online com FakeWS, sem rede)


class Clock:
    def __init__(self) -> None:
        self.t = 1000.0

    def __call__(self) -> float:
        return self.t


@pytest.fixture
def guard(env):  # noqa: F811
    c, conn, acc_id, store = env
    conn.estado.update(level=300, activeId=12, noCentro=False, pokemons=[
        {"id": 11, "nome": "Blastoise", "level": 90, "slot": 0, "hp": 400, "maxHp": 500},
        {"id": 12, "nome": "Charizard", "level": 120, "slot": 1, "hp": 400, "maxHp": 400},
    ])
    conn.antiwipe = None
    clock = Clock()
    g = LeadGuard(conn, store, clock=clock)
    return g, conn, store, clock, acc_id, c


def principal(store, acc_id, pid):
    store.set_setting(f"focus_id:{acc_id}", str(pid))


def test_without_a_principal_it_never_touches_the_lead(guard):
    g, conn, store, clock, acc_id, _ = guard
    clock.t += 100
    assert g.tick() is None
    clock.t += 100
    assert g.tick() is None


def test_gives_the_lead_back_after_the_game_swapped_it(guard):
    g, conn, store, clock, acc_id, _ = guard
    principal(store, acc_id, 11)                    # o principal é o Blastoise; o jogo deixou o Charizard em campo
    assert g.tick() is None                         # ainda não está estável
    clock.t += SETTLE_S + 0.1
    assert g.tick() == 11


def test_does_nothing_while_the_principal_is_fainted(guard):
    g, conn, store, clock, acc_id, _ = guard
    principal(store, acc_id, 11)
    conn.estado["pokemons"][0]["hp"] = 0
    clock.t += 60
    assert g.tick() is None
    conn.estado["pokemons"][0]["hp"] = 300          # voltou (Revive/cura): a contagem recomeça
    assert g.tick() is None
    clock.t += SETTLE_S + 0.1
    assert g.tick() == 11


@pytest.mark.parametrize("change", [{"noCentro": True}, {"level": 10}])
def test_waits_while_in_the_center_or_when_the_game_would_refuse(guard, change):
    g, conn, store, clock, acc_id, _ = guard
    principal(store, acc_id, 11)
    conn.estado.update(change)
    clock.t += 60
    assert g.tick() is None


def test_waits_for_the_anti_wipe_to_finish(guard):
    g, conn, store, clock, acc_id, _ = guard
    principal(store, acc_id, 11)

    class Busy:
        state = "going"

    conn.antiwipe = Busy()
    clock.t += 60
    assert g.tick() is None


def test_gives_up_after_a_few_refusals_and_says_so(guard):
    g, conn, store, clock, acc_id, _ = guard
    principal(store, acc_id, 11)
    assert g.tick() is None                         # começa a contar o tempo estável
    clock.t += SETTLE_S + 0.1
    for _ in range(MAX_TRIES):
        assert g.tick() == 11
        clock.t += RETRY_S + 0.1
    assert g.tick() is None and g.tick() is None
    conn.estado["activeId"] = 11                    # funcionou depois: o episódio acaba
    assert g.tick() is None
    conn.estado["activeId"] = 12
    clock.t += SETTLE_S + 0.1
    assert g.tick() is None
    clock.t += SETTLE_S + 0.1
    assert g.tick() == 11                           # novo episódio, tentativas zeradas


def test_principal_outside_the_team_is_left_alone(guard):
    g, conn, store, clock, acc_id, _ = guard
    principal(store, acc_id, 999)
    clock.t += 60
    assert g.tick() is None


def test_picking_a_lead_by_hand_becomes_the_new_principal(guard):
    g, conn, store, clock, acc_id, c = guard
    principal(store, acc_id, 11)
    assert c.post(f"/api/accounts/{acc_id}/lead", json={"pokemonId": 12}, headers=H).status_code == 200
    assert store.get_setting(f"focus_id:{acc_id}").strip() == "12"
    conn.estado["activeId"] = 12
    clock.t += 60
    assert g.tick() is None                         # a escolha da pessoa não é desfeita


def test_picking_a_lead_by_hand_does_not_invent_a_principal(guard):
    g, conn, store, clock, acc_id, c = guard
    assert c.post(f"/api/accounts/{acc_id}/lead", json={"pokemonId": 11}, headers=H).status_code == 200
    assert store.get_setting(f"focus_id:{acc_id}").strip() == ""
    assert json.loads(json.dumps(conn.hunt._ws.sent[-1]))["t"] == "team.active"
