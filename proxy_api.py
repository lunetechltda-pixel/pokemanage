"""Proxies salvos: cadastro, teste e exclusão (tela Configurações → Proxies). A senha entra e nunca volta."""
from __future__ import annotations

import asyncio
import logging
import re
from typing import TYPE_CHECKING
from urllib.parse import unquote

from fastapi import FastAPI, Query, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel

import browser_proxy
import config
from store import Store

if TYPE_CHECKING:
    from manager import AccountManager

log = logging.getLogger("proxy_api")

SCHEMES = ("http", "socks5")
LABEL_MAX = 40
IMPORT_MAX = 20                         # linhas por colagem

_FOUR = re.compile(r"^(\[[^\]\s]+\]|[^:@/\s]+):(\d{1,5}):([^:\s]*):(\S*)$")        # host:porta:usuario:senha
_URL = re.compile(r"^(?:(\S*)@)?(\[[^\]\s]+\]|[^:@/\s]+):(\d{1,5})/?$")               # usuario:senha@host:porta
_CONNECTION = ("scheme", "host", "port", "username", "password")


class ProxyForm(BaseModel):
    label: str = ""
    scheme: str = "http"
    host: str = ""
    port: int = 0
    username: str = ""
    password: str | None = None        # vazio ao editar = manter a senha guardada


def _clean(body: ProxyForm, keep_password: str = "") -> dict:
    label, host, scheme = body.label.strip(), body.host.strip(), body.scheme.strip().lower()
    if not label or len(label) > LABEL_MAX:
        raise ValueError(f"Dê um nome ao proxy (até {LABEL_MAX} letras).")
    if not host or any(c.isspace() for c in host) or "/" in host or "@" in host:
        raise ValueError("Informe o host do proxy sem espaços (só o endereço, sem http://).")
    if scheme not in SCHEMES:
        raise ValueError("O tipo do proxy precisa ser http ou socks5.")
    if not 1 <= body.port <= 65535:
        raise ValueError("A porta do proxy precisa estar entre 1 e 65535.")
    return {"label": label, "scheme": scheme, "host": host, "port": body.port, "username": body.username.strip(),
            "password": body.password or keep_password}


def parse_line(line: str) -> dict:
    """Um proxy colado numa linha: `host:porta:usuario:senha` (como os vendedores entregam) ou
    `tipo://usuario:senha@host:porta`. Sem tipo, vale http. A mensagem de erro nunca repete a linha (tem senha)."""
    text, scheme = line.strip(), "http"
    if m := re.match(r"^([A-Za-z0-9]+)://(.*)$", text):
        scheme, text = m[1].lower(), m[2]
    scheme = "socks5" if scheme == "socks5h" else scheme
    if scheme not in SCHEMES:
        raise ValueError("O tipo do proxy precisa ser http ou socks5.")
    if m := _FOUR.match(text):
        host, port, user, password = m.groups()
    elif m := _URL.match(text):
        credentials, host, port = m.groups()
        user, _, password = (credentials or "").partition(":")
        user, password = unquote(user), unquote(password)
    else:
        raise ValueError("Formato não reconhecido. Use host:porta:usuario:senha ou tipo://usuario:senha@host:porta.")
    if not 1 <= int(port) <= 65535:
        raise ValueError("A porta do proxy precisa estar entre 1 e 65535.")
    host = host.strip("[]")
    return {"label": f"{host}:{port}"[:LABEL_MAX], "scheme": scheme, "host": host, "port": int(port),
            "username": user, "password": password}


class ImportForm(BaseModel):
    text: str = ""


def _seats(host: str, rows: list[dict]) -> int:
    """Contas que ocupam vaga neste IP (principal ou reserva, mesmo parado)."""
    host = host.lower()
    return sum(1 for r in rows if r["proxy"] and any(p and p["host"].lower() == host for p in (r["proxy"], r["backup"])))


def register_proxy_routes(app: FastAPI, manager: "AccountManager", store: Store, guard) -> None:
    def view(p: dict, rows: list[dict]) -> dict:
        return {
            "id": p["id"], "label": p["label"], "scheme": p["scheme"], "host": p["host"], "port": p["port"],
            "username": p["username"], "hasPassword": bool(p["password"]),
            "lastCheckAt": p["last_check_at"],
            "lastCheckOk": None if p["last_check_ok"] is None else bool(p["last_check_ok"]),
            "lastIp": p["last_ip"], "lastLatencyMs": p["last_latency_ms"], "lastProvider": p["last_provider"],
            "lastVerdict": p["last_verdict"], "lastError": p["last_error"],
            "primary": [r["nick"] for r in rows if r["proxy_id"] == p["id"]],
            "backup": [r["nick"] for r in rows if r["backup_proxy_id"] == p["id"]],
            "seats": _seats(p["host"], rows),
        }

    def one(proxy_id: int) -> dict:
        return view(store.get_proxy(proxy_id), store.list_accounts())

    def bad(message: str, code: int = 400) -> JSONResponse:
        return JSONResponse({"error": message}, status_code=code)

    @app.get("/api/proxies")
    async def list_proxies(request: Request, tok: str | None = Query(None, alias="token")):
        if (r := guard(request, tok)):
            return r
        rows = store.list_accounts()
        return {"proxies": [view(p, rows) for p in store.list_proxies()], "maxPerProxy": config.MAX_PER_IP,
                "direct": [r["nick"] for r in rows if not r["proxy"]],
                "loose": [{"nick": r["nick"], "host": r["proxy"]["host"]} for r in rows
                          if r["proxy"] and r["proxy_id"] is None]}

    @app.post("/api/proxies")
    async def add_proxy(body: ProxyForm, request: Request, tok: str | None = Query(None, alias="token")):
        if (r := guard(request, tok)):
            return r
        try:
            data = _clean(body)
        except ValueError as e:
            return bad(str(e))
        return {"ok": True, "proxy": one(store.add_proxy(data))}

    async def check(proxy_id: int) -> dict:
        p = store.get_proxy(proxy_id)
        result = await browser_proxy.check(browser_proxy.proxy_url(p))
        log.info("teste do proxy %s: %s (%s)", p["label"], result["verdict"], result["ip"] or "sem IP")
        store.save_proxy_check(proxy_id, result)
        return result

    async def save_imported(data: dict) -> int:
        """Grava um proxy colado; o mesmo endereço e usuário atualiza a senha em vez de duplicar."""
        key = (data["scheme"], data["host"].lower(), data["port"], data["username"])
        old = next((p for p in store.list_proxies()
                    if (p["scheme"], p["host"].lower(), p["port"], p["username"]) == key), None)
        if old is None:
            return store.add_proxy(data)
        if data["password"] and data["password"] != old["password"]:
            for acc_id in store.update_proxy(old["id"], {**data, "label": old["label"]}):
                await manager.restart(acc_id)
        return old["id"]

    @app.post("/api/proxies/import")
    async def import_proxies(body: ImportForm, request: Request, tok: str | None = Query(None, alias="token")):
        """Importar em 1 clique: cadastra cada linha colada e já testa."""
        if (r := guard(request, tok)):
            return r
        lines = [(n, text.strip()) for n, text in enumerate(body.text.splitlines(), 1) if text.strip()]
        if not lines:
            return bad("Cole pelo menos um proxy.")
        if len(lines) > IMPORT_MAX:
            return bad(f"Cole no máximo {IMPORT_MAX} proxies por vez.")

        async def one_line(number: int, text: str) -> dict:
            try:
                data = parse_line(text)
            except ValueError as e:
                return {"line": number, "ok": False, "error": str(e)}
            proxy_id = await save_imported(data)
            working = (await check(proxy_id))["ok"]
            return {"line": number, "ok": True, "working": working, "proxy": one(proxy_id)}

        return {"ok": True, "results": await asyncio.gather(*(one_line(n, t) for n, t in lines))}

    @app.patch("/api/proxies/{proxy_id}")
    async def edit_proxy(proxy_id: int, body: ProxyForm, request: Request,
                         tok: str | None = Query(None, alias="token")):
        if (r := guard(request, tok)):
            return r
        old = store.get_proxy(proxy_id)
        if old is None:
            return bad("proxy não encontrado", 404)
        try:
            data = _clean(body, old["password"])
        except ValueError as e:
            return bad(str(e))
        if data["host"].lower() != old["host"].lower() and manager.host_is_full(data["host"], store.proxy_users(proxy_id)):
            return bad("Esse endereço passaria do limite de contas por IP. Tire contas dele antes.", 409)
        users = store.update_proxy(proxy_id, data)
        if any(data[k] != old[k] for k in _CONNECTION):
            for acc_id in users:
                await manager.restart(acc_id)
        else:
            manager.rename_proxies(users)
        return {"ok": True, "proxy": one(proxy_id)}

    @app.delete("/api/proxies/{proxy_id}")
    async def delete_proxy(proxy_id: int, request: Request, tok: str | None = Query(None, alias="token")):
        if (r := guard(request, tok)):
            return r
        if store.get_proxy(proxy_id) is None:
            return bad("proxy não encontrado", 404)
        if users := store.proxy_users(proxy_id):
            nicks = ", ".join(row["nick"] for row in store.list_accounts() if row["id"] in users)
            return bad(f"Proxy em uso por: {nicks}. Troque o proxy dessas contas antes de excluir.", 409)
        store.delete_proxy(proxy_id)
        return {"ok": True}

    @app.post("/api/proxies/{proxy_id}/test")
    async def test_proxy(proxy_id: int, request: Request, tok: str | None = Query(None, alias="token")):
        if (r := guard(request, tok)):
            return r
        if store.get_proxy(proxy_id) is None:
            return bad("proxy não encontrado", 404)
        try:
            result = await check(proxy_id)
        except browser_proxy.ProxyFormatError as e:
            return bad(str(e))
        return {"ok": result["ok"], "proxy": one(proxy_id)}
