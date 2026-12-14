"""Tarefas de fundo que não somem sem rastro.

`spawn`: dispara uma tarefa e guarda a referência (o asyncio só guarda uma referência fraca: sem isto,
a tarefa pode ser coletada antes de terminar) e registra no log qualquer exceção em vez de perdê-la.
`supervise`: mantém um laço de fundo de pé: se ele cair por erro, registra e recomeça com espera crescente.
"""
from __future__ import annotations

import asyncio
import logging
import time
from typing import Awaitable, Callable

log = logging.getLogger("tasks")

_live: set[asyncio.Task] = set()


def live() -> set[asyncio.Task]:
    """As tarefas disparadas por `spawn` que ainda não terminaram."""
    return set(_live)


def _finished(task: asyncio.Task) -> None:
    _live.discard(task)
    if task.cancelled():
        return
    exc = task.exception()
    if exc is not None:
        log.error("tarefa %s terminou com erro", task.get_name(), exc_info=exc)


def spawn(coro: Awaitable, name: str) -> asyncio.Task:
    task = asyncio.get_running_loop().create_task(coro, name=name)
    _live.add(task)
    task.add_done_callback(_finished)
    return task


def dropped(exc: BaseException) -> bool:
    """Falha passageira e esperada (conta fora do ar, Market sem resposta): basta uma linha no log, sem rastro."""
    from market import MarketError
    return isinstance(exc, (ConnectionError, MarketError)) or str(exc) == "conta offline"


async def supervise(name: str, factory: Callable[[], Awaitable], *, first_delay: float = 1.0,
                    max_delay: float = 30.0, healthy_after: float = 60.0) -> None:
    """Roda `factory()` até ela terminar sozinha. Se cair por erro, registra e roda de novo depois de uma espera
    que dobra a cada queda seguida (volta ao início se o laço durou `healthy_after` segundos). Cancelar a tarefa cancela o laço."""
    delay = first_delay
    while True:
        started = time.monotonic()
        try:
            await factory()
            return
        except asyncio.CancelledError:
            raise
        except Exception:  # noqa: BLE001 - o laço de fundo nunca pode sumir calado
            log.exception("[%s] o laço caiu; recomeçando em %.1fs", name, delay)
        if time.monotonic() - started >= healthy_after:
            delay = first_delay
        await asyncio.sleep(delay)
        delay = min(delay * 2, max_delay)
