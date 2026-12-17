"""Quem pode mandar a conta caçar: perfil "Nenhum", pausa por desistência e prioridade da Prey."""
import asyncio
import json

import pytest

from config import AccountConfig, Settings
from connection import AccountConnection
from hunt_control import HuntControl

ACC = AccountConfig(index=1, nick="Ash", token="tok_" + "a" * 20, device_id="dev-12345678", proxy=None)
SET = Settings("wss://x.example", frozenset({4001}), [])


def make(store, **estado):
    conn = AccountConnection(ACC, SET)
    conn.estado.update(estado)
    now = {"t": 1_000_000.0}
    conn.control = HuntControl(conn, store, clock=lambda: now["t"])
    return conn, now


def surrender(conn):
    conn.tap_sent(json.dumps({"t": "centro.desistir"}))


def test_surrender_in_the_window_pauses_hunting_for_three_minutes(store):
    conn, now = make(store, huntSlug="rattata")
    surrender(conn)
    assert conn.control.pause_left() == 180
    assert conn.queue_hunt("dragonite") is False and conn.pending_hunt is None
    now["t"] += 181
    assert conn.control.pause_left() == 0
    assert conn.queue_hunt("dragonite") is True


def test_the_pause_time_is_configurable_and_zero_turns_it_off(store):
    store.set_setting("surrender_pause_min", "10")
    conn, _ = make(store, huntSlug="rattata")
    surrender(conn)
    assert conn.control.pause_left() == 600
    store.set_setting("surrender_pause_min", "0")
    other, _ = make(store, huntSlug="rattata")
    other.control.resume()
    surrender(other)
    assert other.control.pause_left() == 0


def test_the_pause_cancels_what_was_queued_and_survives_a_restart(store):
    conn, _ = make(store, huntSlug="rattata")
    conn.queue_hunt("dragonite")
    surrender(conn)
    assert conn.pending_hunt is None
    again, _ = make(store)
    assert again.control.pause_left() == 180


def test_resume_now_goes_back_to_the_hunt_from_before(store):
    conn, _ = make(store, huntSlug="rattata", noCentro=False)
    surrender(conn)
    conn.estado.update(noCentro=True, huntSlug=None)
    conn.resume_hunt()
    assert conn.control.pause_left() == 0 and conn.pending_hunt == "rattata"


def test_a_profile_set_to_none_blocks_every_automatic_hunt_but_not_a_click(store):
    conn, _ = make(store)
    conn.control.set_off(True)
    assert conn.queue_hunt("rattata") is False
    assert conn.queue_hunt("rattata", source="manual") is True
    assert conn.control.off is False                 # escolher uma hunt na mão é pedir para caçar


def test_while_hunting_the_prey_other_automations_are_refused(store):
    conn, _ = make(store)
    conn.control.set_prey({"on": True, "cartela": 0, "pk": 25, "dia": "2026-12-13"})
    assert conn.queue_hunt("rattata") is False
    assert conn.queue_hunt("pikachu-land", source="prey") is True
    assert conn.queue_hunt("rattata", source="manual") is True
    assert conn.control.prey_on is False             # o clique manual encerra a caça à Prey


def test_the_queue_drops_a_hunt_that_became_blocked(store):
    conn, _ = make(store)
    assert conn.queue_hunt("rattata") is True
    conn.control.set_off(True)

    async def run():
        task = asyncio.create_task(conn._hunt_queue_loop())
        await asyncio.sleep(0.4)
        task.cancel()

    asyncio.run(run())
    assert conn.pending_hunt is None


def test_the_hunt_from_the_account_settings_is_not_started_while_blocked(store):
    conn, _ = make(store)
    conn.control.set_off(True)
    assert conn.may_hunt() is False
    conn.control.set_off(False)
    assert conn.may_hunt() is True


# ---------------------------------------------------------------- Centro Pokémon: pausa curta; Torre: nada pausa
def go_center(conn):
    conn.tap_sent(json.dumps({"t": "centro.ir"}))


def test_going_to_the_pokemon_center_in_the_window_pauses_for_two_minutes(store):
    conn, now = make(store, huntSlug="rattata")
    go_center(conn)
    assert conn.control.pause_left() == 120
    assert "Centro Pokémon" in conn.control.blocker("auto")
    assert conn.queue_hunt("dragonite") is False
    now["t"] += 121
    assert conn.control.pause_left() == 0 and conn.queue_hunt("dragonite") is True


def test_the_center_pause_is_configurable_and_zero_turns_it_off(store):
    store.set_setting("center_pause_min", "5")
    conn, _ = make(store, huntSlug="rattata")
    go_center(conn)
    assert conn.control.pause_left() == 300
    store.set_setting("center_pause_min", "0")
    other, _ = make(store, huntSlug="rattata")
    other.control.resume()
    go_center(other)
    assert other.control.pause_left() == 0


def test_a_longer_surrender_pause_is_not_shortened_by_a_center_click(store):
    conn, _ = make(store, huntSlug="rattata")
    surrender(conn)
    go_center(conn)
    assert conn.control.pause_left() == 180
    assert "desistiu" in conn.control.blocker("auto")


def test_inside_the_tower_a_center_click_pauses_nothing(store):
    conn, _ = make(store, huntSlug="rattata")
    conn.tower_busy = True
    go_center(conn)
    assert conn.control.pause_left() == 0
