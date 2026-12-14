"""B5 e supervisor: tarefa solta não some sem rastro, e laço de fundo que cai volta sozinho."""
import asyncio
import gc
import logging

import pytest

import tasks


def test_spawn_logs_an_exception_instead_of_losing_it(caplog):
    async def go():
        async def boom():
            raise RuntimeError("falhou de vez")

        t = tasks.spawn(boom(), "teste-boom")
        await asyncio.gather(t, return_exceptions=True)
        await asyncio.sleep(0)

    with caplog.at_level(logging.ERROR):
        asyncio.run(go())
    assert any("teste-boom" in r.getMessage() and "falhou de vez" in (r.exc_text or r.getMessage() or "") for r in caplog.records)


def test_spawn_keeps_the_task_alive_until_it_finishes():
    async def go():
        done = []

        async def slow():
            await asyncio.sleep(0.05)
            done.append(1)

        tasks.spawn(slow(), "teste-slow")        # ninguém guarda a referência
        gc.collect()
        await asyncio.sleep(0.2)
        return done, tasks.live()

    done, live = asyncio.run(go())
    assert done == [1] and not live               # terminou, e saiu do registro


def test_supervise_restarts_a_loop_that_crashes(caplog):
    async def go():
        runs = []

        async def loop():
            runs.append(1)
            if len(runs) < 3:
                raise ValueError("caiu")
            await asyncio.sleep(10)                # a terceira vez fica de pé

        t = asyncio.create_task(tasks.supervise("teste-loop", loop, first_delay=0.01))
        for _ in range(100):
            if len(runs) >= 3:
                break
            await asyncio.sleep(0.02)
        alive = not t.done()
        t.cancel()
        await asyncio.gather(t, return_exceptions=True)
        return len(runs), alive

    with caplog.at_level(logging.ERROR):
        runs, alive = asyncio.run(go())
    assert runs == 3 and alive
    assert sum("teste-loop" in r.getMessage() for r in caplog.records) == 2     # um log por queda


def test_supervise_does_not_swallow_cancellation():
    async def go():
        async def loop():
            await asyncio.sleep(10)

        t = asyncio.create_task(tasks.supervise("teste-cancel", loop, first_delay=0.01))
        await asyncio.sleep(0.05)
        t.cancel()
        with pytest.raises(asyncio.CancelledError):
            await t

    asyncio.run(go())


def test_supervise_returns_when_the_loop_ends_normally():
    async def go():
        async def loop():
            return None

        await asyncio.wait_for(tasks.supervise("teste-fim", loop, first_delay=0.01), 1)

    asyncio.run(go())
