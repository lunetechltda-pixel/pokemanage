"""Botão "Atualizar" do painel: aplica os pacotes de `atualizacoes/` e recarrega o que mudou.

Só a interface mudou  -> a tela recarrega e as contas continuam conectadas.
O código do bot mudou -> o app reinicia sozinho (as contas reconectam em alguns segundos).
Nenhum arquivo é recebido pela rede: só se aplica o que já está na pasta deste computador.
"""
from __future__ import annotations

import asyncio
import logging
import os
import sys
from typing import TYPE_CHECKING, Callable

from fastapi import FastAPI, Query, Request
from fastapi.responses import JSONResponse

import atualizador as at
from desktop import app_home

if TYPE_CHECKING:
    from auth import Auth

log = logging.getLogger("core")

RESTART_CODE = 75          # o lancador.py abre o app de novo quando ele sai com este código


def _restart_soon() -> None:
    def leave() -> None:
        log.warning("Reiniciando para usar a versão nova…")
        logging.shutdown()
        os._exit(RESTART_CODE)

    asyncio.get_running_loop().call_later(1.5, leave)          # dá tempo de a resposta chegar ao painel


class Core:
    def __init__(self, root: str = at.ROOT, home: str | None = None, supervised: bool | None = None,
                 restart: Callable[[], None] = _restart_soon) -> None:
        self.root = root
        self.home = home or app_home()
        self.supervised = os.getenv("POKEIDLE_SUPERVISED") == "1" if supervised is None else supervised
        self.restart = restart
        self.supported = not getattr(sys, "frozen", False)     # no .exe o código está preso dentro dele
        self._running = at.code_fingerprint(root)
        self._lock = asyncio.Lock()

    def public(self) -> dict:
        pending = at.pending(self.root)
        restart_needed = at.code_fingerprint(self.root) != self._running
        return {"version": at.read_version(self.root), "supported": self.supported,
                "pending": pending, "restartNeeded": restart_needed, "ui": at.ui_fingerprint(self.root),
                "newVersion": at.waiting_version(self.root) if pending or restart_needed else None}

    async def update(self) -> dict:
        if not self.supported:
            raise at.UpdateError("Esta instalação é o .exe antigo. Rode o instalar.bat da pasta do projeto uma vez.")
        if self._lock.locked():
            raise at.UpdateError("Já há uma atualização em andamento.")
        async with self._lock:
            applied = (await asyncio.to_thread(at.apply_pending, self.root, self.home))["applied"]
        out = {"applied": applied, "version": at.read_version(self.root), "restarting": False}
        if at.code_fingerprint(self.root) == self._running:
            out["message"] = "Tela recarregada. As contas continuam conectadas."
        elif self.supervised:
            self.restart()
            out.update(restarting=True, message="Reiniciando o bot. As contas voltam em alguns segundos.")
        else:
            out["message"] = "Atualizado. Feche e abra o app de novo para usar a versão nova."
        return out


def register_core_routes(app: FastAPI, core: Core, auth: "Auth") -> None:
    @app.get("/api/core")
    async def core_state(request: Request, tok: str | None = Query(None, alias="token")):
        if (r := auth.guard(request, tok)):
            return r
        return core.public()

    @app.post("/api/core/update")
    async def core_update(request: Request, tok: str | None = Query(None, alias="token")):
        if (r := auth.guard(request, tok)):
            return r
        try:
            return await core.update()
        except at.UpdateError as e:
            return JSONResponse({"error": str(e)}, status_code=409)
