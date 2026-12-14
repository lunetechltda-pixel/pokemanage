"""Trocar o Pokémon líder pelo cartão da conta (o `team.active` do jogo)."""
import pytest

from test_actions_api import H, env  # noqa: F401  (fixture: 1 conta online com FakeWS, sem rede)


@pytest.fixture
def team(env):  # noqa: F811
    c, conn, acc_id, _ = env
    conn.estado.update(activeId=11, pokemons=[
        {"id": 11, "nome": "Blastoise", "level": 90, "slot": 0, "hp": 0, "maxHp": 500},
        {"id": 12, "nome": "Charizard", "level": 120, "slot": 1, "hp": 400, "maxHp": 400},
        {"id": 13, "nome": "Mewtwo", "level": 900, "slot": 2, "hp": 400, "maxHp": 400},
        {"id": 99, "nome": "Rattata", "level": 3, "slot": None},
    ])
    return c, conn, acc_id


def sent(conn):
    return [m for m in conn.hunt._ws.sent if m["t"] == "team.active"]


def test_lists_only_the_team_in_slot_order(team):
    c, _, acc_id = team
    got = c.get(f"/api/accounts/{acc_id}/team", headers=H).json()["team"]
    assert [(p["name"], p["level"], p["active"]) for p in got] == [
        ("Blastoise", 90, True), ("Charizard", 120, False), ("Mewtwo", 900, False)]
    assert got[2]["usable"] is False                    # acima do nível do treinador (300)


def test_switching_sends_the_game_command(team):
    c, conn, acc_id = team
    r = c.post(f"/api/accounts/{acc_id}/lead", json={"pokemonId": 12}, headers=H)
    assert r.status_code == 200 and sent(conn) == [{"t": "team.active", "pokemonId": 12}]


@pytest.mark.parametrize("poke_id, why", [(99, "equipe"), (12345, "equipe"), (13, "nível")])
def test_refuses_what_the_game_would_refuse(team, poke_id, why):
    c, conn, acc_id = team
    r = c.post(f"/api/accounts/{acc_id}/lead", json={"pokemonId": poke_id}, headers=H)
    assert r.status_code == 409 and why in r.json()["error"] and sent(conn) == []


def test_waits_the_three_seconds_while_the_current_one_is_fighting(team):
    c, conn, acc_id = team
    conn.estado["pokemons"][0]["hp"] = 500              # o atual ainda luta
    assert c.post(f"/api/accounts/{acc_id}/lead", json={"pokemonId": 12}, headers=H).status_code == 200
    r = c.post(f"/api/accounts/{acc_id}/lead", json={"pokemonId": 12}, headers=H)
    assert r.status_code == 429 and "segundo" in r.json()["error"]
    assert len(sent(conn)) == 1


def test_offline_account(team):
    from connection import State

    c, conn, acc_id = team
    conn.state = State.OFFLINE if hasattr(State, "OFFLINE") else State.CONNECTING
    assert c.post(f"/api/accounts/{acc_id}/lead", json={"pokemonId": 12}, headers=H).status_code == 409
