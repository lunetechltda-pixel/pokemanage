"""B2: o laço das bolas não pode morrer em silêncio por um erro inesperado, nem deixar o slot preso em `_pending`."""
import asyncio
import json
import time

import config
from balls import BallManager


class Ok:
    def __init__(self):
        self.sent = []

    async def send(self, text):
        self.sent.append(json.loads(text))


class Boom:
    """Primeiro envio falha com um erro que não é ConnectionError; os seguintes funcionam."""

    def __init__(self):
        self.calls = 0
        self.sent = []

    async def send(self, text):
        self.calls += 1
        if self.calls == 1:
            raise RuntimeError("erro inesperado no envio")
        self.sent.append(json.loads(text))


def _run(mgr, ws, seconds=3.0):
    async def go():
        mgr.bind(ws)
        mgr._corpses[1] = time.monotonic() + 30
        task = asyncio.create_task(mgr.run_forever())
        for _ in range(int(seconds / 0.05)):
            if getattr(ws, "sent", None):
                break
            await asyncio.sleep(0.05)
        alive = not task.done()
        task.cancel()
        await asyncio.gather(task, return_exceptions=True)
        return alive

    return asyncio.run(go())


def test_unexpected_error_in_a_tick_does_not_kill_the_loop(monkeypatch):
    monkeypatch.setattr(config, "BALL_THROW_COOLDOWN_S", 0.0)
    mgr = BallManager("t", {"balls": {"4": 10}}, (4,))
    real, falhou = mgr._pick_ball, []

    def pick():
        if not falhou:
            falhou.append(1)
            raise TypeError("estado estranho")
        return real()

    mgr._pick_ball = pick
    ws = Ok()
    alive = _run(mgr, ws)
    assert alive and ws.sent == [{"t": "ball.throw", "ballId": 4, "slot": 1}]


def test_unexpected_send_error_frees_the_slot_and_the_loop_retries(monkeypatch):
    monkeypatch.setattr(config, "BALL_THROW_COOLDOWN_S", 0.0)
    mgr = BallManager("t", {"balls": {"4": 10}}, (4,))
    ws = Boom()
    alive = _run(mgr, ws)
    assert alive and ws.sent == [{"t": "ball.throw", "ballId": 4, "slot": 1}]
