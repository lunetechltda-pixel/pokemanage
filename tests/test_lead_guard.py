"""Guarda do principal: o jogo troca o líder quando ele desmaia; a guarda devolve o posto, e só a quem a pessoa definiu.

Regras que estes testes seguram (o bug do Typhlosion que virava Tyranitar ao relogar):
- o principal é o que a pessoa ESCOLHEU (`lead_id`: clique no cartão ou escolha em Automações), nunca o Foco padrão;
- a guarda só age depois de ver o principal em campo NESTA conexão e de vê-lo desmaiar (troca causada pelo jogo);
- relogar, trocar à mão no jogo ou reconectar nunca mexem no líder.
"""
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
    conn.estado.update(level=300, activeId=11, noCentro=False, pokemons=[
        {"id": 11, "nome": "Blastoise", "level": 90, "slot": 0, "hp": 400, "maxHp": 500},
        {"id": 12, "nome": "Charizard", "level": 120, "slot": 1, "hp": 400, "maxHp": 400},
    ])
    conn.antiwipe = None
    clock = Clock()
    g = LeadGuard(conn, store, clock=clock)
    return g, conn, store, clock, acc_id, c


def principal(store, acc_id, pid):
    store.set_setting(f"lead_id:{acc_id}", str(pid))


def swapped_by_the_game(g, conn):
    """O Blastoise (principal) está em campo, desmaia e o jogo põe o Charizard no lugar. O Revive o devolve vivo."""
    assert g.tick() is None                         # visto em campo
    conn.estado["pokemons"][0]["hp"] = 0
    conn.estado["activeId"] = 12
    assert g.tick() is None                         # desmaiou
    conn.estado["pokemons"][0]["hp"] = 300          # voltou (Revive/cura)


def test_without_a_principal_it_never_touches_the_lead(guard):
    g, conn, store, clock, acc_id, _ = guard
    swapped_by_the_game(g, conn)
    clock.t += 100
    assert g.tick() is None
    clock.t += 100
    assert g.tick() is None


def test_the_default_focus_is_not_a_principal(guard):
    """Foco padrão de perfil (primeiro slot) só protege contra wipe: não é uma escolha de líder."""
    g, conn, store, clock, acc_id, _ = guard
    store.set_setting(f"focus_id:{acc_id}", "11")
    swapped_by_the_game(g, conn)
    clock.t += 100
    assert g.tick() is None


def test_gives_the_lead_back_after_the_game_swapped_it(guard):
    g, conn, store, clock, acc_id, _ = guard
    principal(store, acc_id, 11)
    swapped_by_the_game(g, conn)
    assert g.tick() is None                         # ainda não está estável
    clock.t += SETTLE_S + 0.1
    assert g.tick() == 11


def test_relogin_with_another_lead_is_left_alone(guard):
    """O bug: a pessoa usava o Charizard e o Foco era o Blastoise; ao relogar o líder voltava sozinho para ele."""
    g, conn, store, clock, acc_id, _ = guard
    principal(store, acc_id, 11)
    conn.estado["activeId"] = 12                    # a conexão nova já começa com o Charizard em campo
    for _ in range(5):
        clock.t += 60
        assert g.tick() is None


def test_a_swap_made_by_hand_in_the_game_is_not_undone(guard):
    g, conn, store, clock, acc_id, _ = guard
    principal(store, acc_id, 11)
    assert g.tick() is None                         # o principal está em campo
    conn.estado["activeId"] = 12                    # a pessoa trocou no jogo; ninguém desmaiou
    for _ in range(5):
        clock.t += 60
        assert g.tick() is None


def test_losing_the_connection_forgets_what_was_seen(guard):
    g, conn, store, clock, acc_id, _ = guard
    principal(store, acc_id, 11)
    assert g.tick() is None                         # visto em campo
    conn.hunt._ws = None                            # caiu (can_send passa a ser falso)
    assert g.tick() is None
    conn.hunt._ws = object()
    conn.estado["activeId"] = 12                    # reconectou com outro líder
    conn.estado["pokemons"][0]["hp"] = 0
    assert g.tick() is None
    conn.estado["pokemons"][0]["hp"] = 300
    clock.t += 100
    assert g.tick() is None                         # não viu o principal em campo nesta conexão: não mexe


def test_does_nothing_while_the_principal_is_fainted(guard):
    g, conn, store, clock, acc_id, _ = guard
    principal(store, acc_id, 11)
    assert g.tick() is None
    conn.estado["pokemons"][0]["hp"] = 0
    conn.estado["activeId"] = 12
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
    swapped_by_the_game(g, conn)
    conn.estado.update(change)
    clock.t += 60
    assert g.tick() is None


def test_waits_for_the_anti_wipe_to_finish(guard):
    g, conn, store, clock, acc_id, _ = guard
    principal(store, acc_id, 11)
    swapped_by_the_game(g, conn)

    class Busy:
        state = "going"

    conn.antiwipe = Busy()
    clock.t += 60
    assert g.tick() is None


def test_gives_up_after_a_few_refusals_and_says_so(guard):
    g, conn, store, clock, acc_id, _ = guard
    principal(store, acc_id, 11)
    swapped_by_the_game(g, conn)
    assert g.tick() is None                         # começa a contar o tempo estável
    clock.t += SETTLE_S + 0.1
    for _ in range(MAX_TRIES):
        assert g.tick() == 11
        clock.t += RETRY_S + 0.1
    assert g.tick() is None and g.tick() is None
    conn.estado["activeId"] = 11                    # funcionou depois: o episódio acaba
    assert g.tick() is None
    swapped_by_the_game(g, conn)                    # novo episódio, tentativas zeradas
    clock.t += SETTLE_S + 0.1
    assert g.tick() is None
    clock.t += SETTLE_S + 0.1
    assert g.tick() == 11


def test_principal_outside_the_team_is_left_alone(guard):
    g, conn, store, clock, acc_id, _ = guard
    principal(store, acc_id, 999)
    clock.t += 60
    assert g.tick() is None


def test_picking_a_lead_by_hand_becomes_the_new_principal(guard):
    g, conn, store, clock, acc_id, c = guard
    principal(store, acc_id, 11)
    assert c.post(f"/api/accounts/{acc_id}/lead", json={"pokemonId": 12}, headers=H).status_code == 200
    assert store.get_setting(f"lead_id:{acc_id}").strip() == "12"
    conn.estado["activeId"] = 12
    clock.t += 60
    assert g.tick() is None                         # a escolha da pessoa não é desfeita


def test_picking_a_lead_by_hand_keeps_the_protected_focus_in_step(guard):
    g, conn, store, clock, acc_id, c = guard
    store.set_setting(f"focus_id:{acc_id}", "11")
    assert c.post(f"/api/accounts/{acc_id}/lead", json={"pokemonId": 12}, headers=H).status_code == 200
    assert store.get_setting(f"focus_id:{acc_id}").strip() == "12"
    assert json.loads(json.dumps(conn.hunt._ws.sent[-1]))["t"] == "team.active"


def test_choosing_the_focus_in_automation_sets_the_principal_only_when_it_changes(guard):
    g, conn, store, clock, acc_id, c = guard
    url = f"/api/accounts/{acc_id}/focus"
    assert c.put(url, json={"focusId": 11, "mode": "revive"}, headers=H).status_code == 200
    assert store.get_setting(f"lead_id:{acc_id}").strip() == "11"      # escolha explícita
    store.set_setting(f"focus_id:{acc_id}", "12")                      # (padrão de perfil mudou o Foco)
    assert c.put(url, json={"focusId": 12, "mode": "center"}, headers=H).status_code == 200
    assert store.get_setting(f"lead_id:{acc_id}").strip() == "11"      # só trocou o modo: o principal fica
    assert c.put(url, json={"focusId": 11, "mode": "center"}, headers=H).status_code == 200
    assert store.get_setting(f"lead_id:{acc_id}").strip() == "11"
    assert c.put(url, json={"focusId": None, "mode": "off"}, headers=H).status_code == 200
    assert store.get_setting(f"lead_id:{acc_id}").strip() == ""        # tirou a proteção: sem principal
