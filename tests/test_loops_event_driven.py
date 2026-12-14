"""Passo 7: as bolas e a fila de hunt dormem até haver o que fazer, em vez de conferir de 0,2 em 0,2 s."""
import asyncio
import json
import time

import config
from balls import BallManager
from test_actions_api import env  # noqa: F401 - fixture da conta falsa


class Timed:
    def __init__(self):
        self.sent = []

    async def send(self, text):
        self.sent.append((time.monotonic(), json.loads(text)))


def _mgr(ws):
    mgr = BallManager("t", {"balls": {"4": 10}}, (4,))
    mgr.bind(ws)
    return mgr


def _counting(mgr):
    n = {"ticks": 0}
    real = mgr._tick

    async def tick():
        n["ticks"] += 1
        return await real()

    mgr._tick = tick
    return n


def _corpse(slot):
    return {"t": "batalha", "ev": [{"k": "morte", "quem": "selvagem", "slot": slot, "nome": "Rattata"}]}


def test_idle_ball_loop_does_not_poll():
    async def go():
        mgr = _mgr(Timed())
        n = _counting(mgr)
        task = asyncio.create_task(mgr.run_forever())
        await asyncio.sleep(1.0)
        task.cancel()
        await asyncio.gather(task, return_exceptions=True)
        return n["ticks"]

    assert asyncio.run(go()) <= 2          # antes: ~5 conferências por segundo, sem nada para fazer


def test_a_corpse_wakes_the_ball_loop_at_once(monkeypatch):
    monkeypatch.setattr(config, "BALL_THROW_COOLDOWN_S", 0.0)

    async def go():
        ws = Timed()
        mgr = _mgr(ws)
        task = asyncio.create_task(mgr.run_forever())
        await asyncio.sleep(0.5)                              # parada, sem nada para jogar
        t0 = time.monotonic()
        mgr.handle_frame(_corpse(1))
        while not ws.sent and time.monotonic() - t0 < 1.0:
            await asyncio.sleep(0.005)
        task.cancel()
        await asyncio.gather(task, return_exceptions=True)
        return ws.sent[0][0] - t0 if ws.sent else None

    delay = asyncio.run(go())
    assert delay is not None and delay < 0.08


def test_ball_cooldown_is_waited_precisely_without_polling(monkeypatch):
    monkeypatch.setattr(config, "BALL_THROW_COOLDOWN_S", 0.4)

    async def go():
        ws = Timed()
        mgr = _mgr(ws)
        n = _counting(mgr)
        task = asyncio.create_task(mgr.run_forever())
        await asyncio.sleep(0.1)
        mgr.handle_frame(_corpse(1))
        mgr.handle_frame(_corpse(2))
        await asyncio.sleep(0.9)
        task.cancel()
        await asyncio.gather(task, return_exceptions=True)
        return ws.sent, n["ticks"]

    sent, ticks = asyncio.run(go())
    assert [m["slot"] for _, m in sent] == [1, 2]
    gap = sent[1][0] - sent[0][0]
    assert 0.4 <= gap < 0.48                # o intervalo do jogo é respeitado, sem passar muito dele
    assert ticks <= 6                       # antes: ~5 por segundo só esperando


def test_idle_hunt_queue_loop_does_not_poll(env, monkeypatch):   # noqa: F811
    _, conn, _, _ = env
    sleeps = []
    real = asyncio.sleep

    async def counting(delay, *a, **k):
        sleeps.append(delay)
        return await real(delay, *a, **k)

    monkeypatch.setattr(asyncio, "sleep", counting)

    async def go():
        task = asyncio.create_task(conn._hunt_queue_loop())
        await real(1.0)
        task.cancel()
        await asyncio.gather(task, return_exceptions=True)

    asyncio.run(go())
    assert sleeps == []                     # antes: um sleep(0,25) por volta, sem nenhuma hunt na fila
