"""Jogando pela janela do navegador, um envio que falha de vez em quando não pode parar o arremesso de bolas."""
import asyncio
import json
import time

import config
from balls import BallManager


class Flaky:
    def __init__(self, fail_first=1):
        self.fail = fail_first
        self.sent = []

    async def send(self, text):
        if self.fail:
            self.fail -= 1
            raise ConnectionError("a janela não respondeu")
        self.sent.append(json.loads(text))


def test_a_failed_send_does_not_stop_the_ball_loop(monkeypatch):
    monkeypatch.setattr(config, "BALL_THROW_COOLDOWN_S", 0.0)

    async def go():
        mgr = BallManager("t", {"balls": {"4": 10}}, (4,))
        ws = Flaky()
        mgr.bind(ws)
        mgr._corpses[1] = time.monotonic() + 30
        task = asyncio.create_task(mgr.run_forever())
        for _ in range(100):
            if ws.sent:
                break
            await asyncio.sleep(0.05)
        alive = not task.done()
        task.cancel()
        await asyncio.gather(task, return_exceptions=True)
        return ws, alive

    ws, alive = asyncio.run(go())
    assert alive and ws.sent == [{"t": "ball.throw", "ballId": 4, "slot": 1}]      # tentou de novo e jogou
