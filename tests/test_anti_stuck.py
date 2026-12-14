"""Personagem parado no Centro Pokémon (0 XP e 0 ouro) e o vigia que o tira de lá."""
import asyncio
import json

from config import AccountConfig, Settings
from connection import AccountConnection, State
from hunt import HuntSession
from hunt_control import HuntControl

ACC = AccountConfig(index=1, nick="Ash", token="tok_" + "a" * 20, device_id="dev-12345678", proxy=None,
                    hunt_slug="numel_hoenn")
SET = Settings("wss://x.example", frozenset({4001}), [])


class Game:
    """Jogo de mentira: confirma a hunt pedida e tira o personagem do Centro, como o jogo faz."""

    def __init__(self, conn):
        self.conn, self.sent = conn, []

    async def send(self, raw):
        msg = json.loads(raw)
        self.sent.append(msg)
        if msg["t"] == "hunt.select":
            self.conn.hunt.handle_frame({"t": "estado", "estado": {"noCentro": False, "huntSlug": msg["slug"]}})
            self.conn.hunt.handle_frame({"t": "batalha", "ev": [{"k": "hunt", "slug": msg["slug"]}]})


def make(store, **estado):
    conn = AccountConnection(ACC, SET)
    conn.state = State.ONLINE
    conn.control = HuntControl(conn, store)
    game = Game(conn)
    conn.hunt.bind(game)
    conn.estado.update({"huntSlug": "numel_hoenn", "noCentro": False, "activeId": 1,
                        "pokemons": [{"id": 1, "hp": 100, "maxHp": 100}]})
    conn.estado.update(estado)
    conn.hunt.session = HuntSession(slug="numel_hoenn")
    return conn, game


def run_queue(conn, seconds=1.0):
    async def go():
        task = asyncio.create_task(conn._hunt_queue_loop())
        await asyncio.sleep(seconds)
        task.cancel()

    asyncio.run(go())


def selects(game):
    return [m["slug"] for m in game.sent if m["t"] == "hunt.select"]


def test_the_queue_sends_the_hunt_again_when_the_character_is_at_the_center(store):
    conn, game = make(store, noCentro=True)      # a sessão ainda aponta para a mesma hunt
    conn.queue_hunt("numel_hoenn")
    run_queue(conn)
    assert selects(game) == ["numel_hoenn"]
    assert conn.estado["noCentro"] is False and conn.pending_hunt is None


def test_the_queue_still_drops_a_hunt_the_account_is_really_in(store):
    conn, game = make(store)
    conn.queue_hunt("numel_hoenn")
    run_queue(conn, 0.6)
    assert selects(game) == [] and conn.pending_hunt is None


# ------------------------------------------------------------------ vigia
def watchdog(conn):
    from anti_stuck import AntiStuck

    now = {"t": 1000.0}
    conn.hunt.clock = lambda: now["t"]
    conn.hunt.mark_progress()
    return AntiStuck(conn, clock=lambda: now["t"]), now


def test_the_watchdog_takes_a_healed_character_out_of_the_center(store):
    conn, _ = make(store, noCentro=True)
    dog, now = watchdog(conn)
    assert dog.tick() is None                    # acabou de chegar: dá tempo de curar
    now["t"] += 9
    assert dog.tick() is None
    now["t"] += 2
    assert dog.tick() == "numel_hoenn"
    assert dog.tick() is None                    # uma vez por janela, sem repetir a cada volta
    now["t"] += 46
    assert dog.tick() == "numel_hoenn"


def test_the_watchdog_forces_the_hunt_after_45s_with_no_kill_and_no_combat(store):
    conn, _ = make(store)
    dog, now = watchdog(conn)
    now["t"] += 44
    assert dog.tick() is None
    now["t"] += 2
    assert dog.tick() == "numel_hoenn"


def test_the_watchdog_leaves_alone_a_character_that_is_fighting_or_killing(store):
    conn, _ = make(store)
    dog, now = watchdog(conn)
    for _ in range(6):                           # inimigo duro: só ataques, sem abate
        now["t"] += 20
        conn.hunt.handle_frame({"t": "batalha", "ev": [{"k": "ataque", "slot": 1, "hpAlvo": 50}]})
        assert dog.tick() is None
    for _ in range(6):
        now["t"] += 40
        conn.hunt.handle_frame({"t": "batalha", "ev": [{"k": "morte", "quem": "selvagem", "xp": 10, "ouro": 5}]})
        assert dog.tick() is None


def test_the_watchdog_does_nothing_when_the_account_should_not_hunt(store):
    conn, _ = make(store, noCentro=True)
    dog, now = watchdog(conn)
    conn.control.set_off(True)                   # perfil de Hunt "Nenhum"
    dog.tick()
    now["t"] += 100
    assert dog.tick() is None
    conn.control.set_off(False)
    conn.control.pause("numel_hoenn")            # desistiu do combate
    now["t"] += 100
    assert dog.tick() is None


def test_going_to_the_center_on_purpose_holds_the_watchdog_until_a_hunt_is_picked(store):
    conn, _ = make(store, noCentro=True)
    dog, now = watchdog(conn)
    conn.tap_sent(json.dumps({"t": "centro.ir"}))        # clique em "Centro" na janela do jogo
    dog.tick()
    now["t"] += 100
    assert dog.tick() is None
    conn.queue_hunt("numel_hoenn", source="manual")
    conn.pending_hunt = None                             # o pedido saiu e o jogo não tirou do Centro
    dog.tick()
    now["t"] += 11
    assert dog.tick() == "numel_hoenn"


def test_time_offline_does_not_count_as_idle(store):
    conn, _ = make(store)
    dog, now = watchdog(conn)
    conn.state = State.CONNECTING
    now["t"] += 300
    assert dog.tick() is None
    conn.state = State.ONLINE
    assert dog.tick() is None
    now["t"] += 46
    assert dog.tick() == "numel_hoenn"


def test_forcing_sends_the_command_even_if_the_game_says_the_account_is_in_the_hunt(store):
    conn, game = make(store)
    conn.force_hunt("numel_hoenn")
    run_queue(conn)
    assert selects(game) == ["numel_hoenn"] and conn.pending_hunt is None
