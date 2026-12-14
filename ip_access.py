"""Login por IP e a área da Kami (administradora).

O IP público identifica quem entra. No computador do bot o cadastro fica no banco da nuvem (cloud_users.py,
supabase/schema.sql): é o banco que lê o IP do pedido e confere a senha. Aqui fica só um hash (scrypt) da
última senha que entrou, para o app abrir sem internet. Quem abre o painel de outro aparelho, e o app enquanto
o schema.sql não foi rodado, usa o cadastro local (SQLite), com o IP consultado por HTTPS.

A Kami tem uma senha própria (nunca escrita no código, nem no instalador): na nuvem ela é criada pelo SQL
Editor; no login local, na primeira vez. Ela vê os IPs cadastrados e reseta senhas: definindo uma nova ou
limpando, para a pessoa criar outra.
"""
from __future__ import annotations

import asyncio
import hmac
import ipaddress
import json
import logging
import time
import urllib.request

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field

from auth import MIN_PASSWORD, SHORT_SESSION_SECONDS, SESSION_SECONDS, hash_password, verify_password
from cloud_users import CloudError, CloudNotReady

log = logging.getLogger("ip_access")

# Serviços que devolvem só o IP de quem pergunta, todos por HTTPS (se um falhar, tenta o próximo).
LOOKUP_URLS = ("https://api.ipify.org?format=json", "https://ifconfig.me/ip", "https://icanhazip.com")
LOOKUP_TIMEOUT_S = 4
CACHE_S = 300


def fetch_public_ip() -> str:
    """IP público desta máquina. Levanta OSError se nenhum serviço respondeu com um IP válido."""
    last: Exception | None = None
    for url in LOOKUP_URLS:
        try:
            req = urllib.request.Request(url, headers={"User-Agent": "PokeIdleManager"})
            with urllib.request.urlopen(req, timeout=LOOKUP_TIMEOUT_S) as r:   # noqa: S310 - URLs fixas, https
                text = r.read(512).decode("utf-8", "replace").strip()
            if text.startswith("{"):
                text = str(json.loads(text).get("ip", ""))
            return str(ipaddress.ip_address(text.strip()))
        except Exception as e:  # noqa: BLE001 - qualquer falha: tenta o serviço seguinte
            last = e
    raise OSError(f"não consegui descobrir o IP público ({last})")


async def identity(auth, request: Request) -> str:
    """Quem está pedindo: o IP público da máquina (acesso local) ou o IP de origem (outro aparelho)."""
    if not auth.local_direct(request):
        return auth.client_ip(request)
    now = time.time()
    if auth._ip_cache and now - auth._ip_cache[1] < CACHE_S:
        return auth._ip_cache[0]
    lookup = auth.ip_lookup or fetch_public_ip
    try:
        ip = str(ipaddress.ip_address(await asyncio.to_thread(lookup)))
    except Exception as e:  # noqa: BLE001
        last = auth.store.get_setting("last_public_ip")
        if not last:
            raise OSError("sem internet para identificar o IP") from e
        log.warning("IP público indisponível (%s): usando o último conhecido", e)
        return last
    auth._ip_cache = (ip, now)
    if auth.store.get_setting("last_public_ip") != ip:
        auth.store.set_setting("last_public_ip", ip)
    return ip


async def call(auth, function: str, **params) -> dict:
    return await asyncio.to_thread(auth.cloud.call, function, **params)


async def cloud_me(auth, request: Request) -> dict | None:
    """O que o banco sabe do IP deste computador. None = vale o cadastro local (outro aparelho, sem banco ou
    banco ainda não preparado). Levanta CloudError quando o banco não respondeu."""
    if auth.cloud is None or not auth.local_direct(request):
        return None
    try:
        me = await call(auth, "pim_me")
    except CloudNotReady:
        return None
    if not me.get("ok"):
        raise CloudError("o banco não identificou o IP")
    if auth.store.get_setting("cloud_ip") != me["ip"]:
        auth.store.set_setting("cloud_ip", me["ip"])
    _drop_outdated(auth, me)
    return me


def _forget(auth, ip: str) -> None:
    """A senha guardada aqui deixou de valer: encerra as sessões e não deixa entrar sem internet com ela."""
    auth.store.delete_sessions_of_ip(ip)
    if auth.store.ip_user(ip):
        auth.store.ip_user_set_hash(ip, "")


def _drop_outdated(auth, me: dict) -> None:
    """Sai quem entrou com uma senha que a Kami já trocou. Na primeira vez que o banco aparece, as sessões do
    login local antigo também saem, para o cadastro chegar à nuvem."""
    if not auth.store.get_setting("cloud_seen"):
        for user in auth.store.ip_users():
            auth.store.delete_sessions_of_ip(user["ip"])
        auth.store.set_setting("cloud_seen", "1")
    known = auth.store.get_setting(f"cloud_pass:{me['ip']}")
    if known and (not me["hasPassword"] or known != str(me["passVersion"])):
        _forget(auth, me["ip"])
        auth.store.set_setting(f"cloud_pass:{me['ip']}", "")


async def sync(auth, request: Request) -> None:
    try:
        await cloud_me(auth, request)
    except CloudError as e:
        log.warning("banco do login indisponível: %s", e)


class RegisterIn(BaseModel):
    password: str = Field(min_length=1, max_length=256)
    confirm: str | None = Field(None, max_length=256)
    code: str | None = Field(None, max_length=128)


class IpLoginIn(BaseModel):
    password: str = Field(min_length=1, max_length=256)
    remember: bool = True


class KamiSetupIn(BaseModel):
    password: str = Field(min_length=1, max_length=256)
    code: str | None = Field(None, max_length=128)


class KamiLoginIn(BaseModel):
    password: str = Field(min_length=1, max_length=256)


class ResetIn(BaseModel):
    ip: str = Field(min_length=1, max_length=64)
    newPassword: str | None = Field(None, max_length=256)
    clear: bool = False


def register_routes(app: FastAPI, auth) -> None:
    def too_many() -> JSONResponse:
        return JSONResponse({"error": "Muitas tentativas. Aguarde 1 minuto."}, status_code=429)

    def short() -> JSONResponse:
        return JSONResponse({"error": f"A senha precisa ter pelo menos {MIN_PASSWORD} caracteres."}, status_code=400)

    def code_ok(request: Request, code: str | None) -> bool:
        return auth.local_direct(request) or bool(code and hmac.compare_digest(code.strip(), auth.setup_code()))

    async def who(request: Request):
        """(ip, dados do banco ou None, banco fora do ar?, resposta de erro)."""
        offline = False
        try:
            me = await cloud_me(auth, request)
        except CloudError as e:
            log.warning("banco do login indisponível: %s", e)
            me, offline = None, True
        if me is not None:
            return me["ip"], me, False, None
        try:
            ip = (offline and auth.store.get_setting("cloud_ip")) or await identity(auth, request)
        except OSError as e:
            return None, None, offline, JSONResponse(
                {"error": f"Não consegui identificar o seu IP: {e}. Verifique a internet e tente de novo."}, status_code=503)
        return ip, None, offline, None

    def no_cloud() -> JSONResponse:
        return JSONResponse({"error": "Não consegui falar com o banco. Verifique a internet e tente de novo."}, status_code=503)

    def wrong() -> JSONResponse:
        return JSONResponse({"error": "Senha incorreta."}, status_code=401)

    def remember_here(ip: str, password: str, version: int) -> None:
        """Cópia local (só o hash) da senha que o banco aceitou."""
        hashed = hash_password(password)
        if auth.store.ip_user(ip):
            auth.store.ip_user_set_hash(ip, hashed)
        else:
            auth.store.ip_user_add(ip, hashed, "user")
        auth.store.set_setting(f"cloud_pass:{ip}", str(version))

    def enter(request: Request, resp: JSONResponse, ip: str, *, remember: bool) -> JSONResponse:
        auth.store.ip_user_touch(ip)
        ttl = SESSION_SECONDS if remember else SHORT_SESSION_SECONDS
        auth.set_cookie(request, resp, auth.new_session(ttl, ip), persistent=remember)
        return resp

    # -------------------------------------------------------------- usuários por IP
    @app.get("/api/auth/ip")
    async def ip_info(request: Request):
        ip, me, _offline, err = await who(request)
        if err:
            return err
        if me is not None:
            return {"ip": ip, "registered": me["registered"], "hasPassword": me["hasPassword"], "needsCode": False,
                    "minPassword": MIN_PASSWORD}
        row = auth.store.ip_user(ip)
        has = bool(row and row["password_hash"])
        return {"ip": ip, "registered": row is not None, "hasPassword": has,
                "needsCode": row is None and not auth.local_direct(request), "minPassword": MIN_PASSWORD}

    @app.post("/api/auth/ip/register")
    async def ip_register(body: RegisterIn, request: Request):
        if auth.limited(request):
            return too_many()
        ip, me, offline, err = await who(request)
        if err:
            return err
        if offline:
            return no_cloud()
        taken = JSONResponse({"error": "Este IP já tem senha: entre com ela."}, status_code=409)
        if me is not None:
            if me["hasPassword"]:
                return taken
            if len(body.password) < MIN_PASSWORD:
                return short()
            if body.confirm is not None and body.confirm != body.password:
                return JSONResponse({"error": "As senhas não são iguais."}, status_code=400)
            try:
                res = await call(auth, "pim_register", p_password=body.password)
            except CloudError:
                return no_cloud()
            if not res.get("ok"):
                return taken if res.get("code") == "exists" else no_cloud()
            remember_here(res["ip"], body.password, res["passVersion"])
            return enter(request, JSONResponse({"ok": True, "ip": res["ip"]}), res["ip"], remember=True)
        row = auth.store.ip_user(ip)
        if row and row["password_hash"]:
            return taken
        if row is None and not code_ok(request, body.code):
            auth.fail(request)
            return JSONResponse({"error": "Código de configuração incorreto (veja o console do bot)."}, status_code=403)
        if len(body.password) < MIN_PASSWORD:
            return short()
        if body.confirm is not None and body.confirm != body.password:
            return JSONResponse({"error": "As senhas não são iguais."}, status_code=400)
        hashed = hash_password(body.password)
        if row:
            auth.store.ip_user_set_hash(ip, hashed)
        else:
            auth.store.ip_user_add(ip, hashed, "user")
        return enter(request, JSONResponse({"ok": True, "ip": ip}), ip, remember=True)

    @app.post("/api/auth/ip/login")
    async def ip_login(body: IpLoginIn, request: Request):
        if auth.limited(request):
            return too_many()
        ip, me, _offline, err = await who(request)
        if err:
            return err
        if me is not None:
            try:
                res = await call(auth, "pim_login", p_password=body.password)
            except CloudError:
                res = None                              # caiu no meio: vale a cópia local
            if res is not None:
                if res.get("ok"):
                    remember_here(res["ip"], body.password, res["passVersion"])
                    return enter(request, JSONResponse({"ok": True, "ip": res["ip"]}), res["ip"], remember=body.remember)
                if res.get("code") == "rate":
                    return too_many()
                if res.get("code") == "unknown":
                    return JSONResponse({"error": "Este IP ainda não tem cadastro."}, status_code=404)
                if res.get("code") == "cleared":
                    return JSONResponse({"error": "A senha deste IP foi limpa: crie uma nova."}, status_code=409)
                auth.fail(request)
                return wrong()
        row = auth.store.ip_user(ip)
        if row is None:
            return JSONResponse({"error": "Este IP ainda não tem cadastro."}, status_code=404)
        if not row["password_hash"]:
            return JSONResponse({"error": "A senha deste IP foi limpa: crie uma nova."}, status_code=409)
        if not verify_password(body.password, row["password_hash"]):
            auth.fail(request)
            return wrong()
        return enter(request, JSONResponse({"ok": True, "ip": ip}), ip, remember=body.remember)

    # -------------------------------------------------------------- Kami
    async def cloud_admin(request: Request):
        """(a Kami está no banco?, dados do banco ou None se ele não respondeu)."""
        try:
            me = await cloud_me(auth, request)
        except CloudError:
            return True, None
        return me is not None, me

    @app.get("/api/admin/status")
    async def admin_status(request: Request):
        cloud, me = await cloud_admin(request)
        if cloud:
            return {"kamiSet": True, "cloud": True,
                    "isAdmin": auth.admin_ok(request) and auth.kami_token is not None,
                    "needsCode": False, "minPassword": MIN_PASSWORD}
        kami = bool(auth.store.get_setting("kami_pw_hash"))
        return {"kamiSet": kami, "isAdmin": auth.admin_ok(request),
                "needsCode": not kami and not auth.local_direct(request), "minPassword": MIN_PASSWORD}

    def kami_session(request: Request) -> JSONResponse:
        resp = JSONResponse({"ok": True})
        auth.set_cookie(request, resp, auth.new_session(SHORT_SESSION_SECONDS), persistent=False)   # a Kami também entra no app
        auth.set_admin_cookie(request, resp, auth.new_admin_session())
        return resp

    @app.post("/api/admin/kami/setup")
    async def kami_setup(body: KamiSetupIn, request: Request):
        cloud, _me = await cloud_admin(request)
        if cloud:
            return JSONResponse({"error": "A senha da Kami é criada no Supabase, pelo SQL Editor."}, status_code=409)
        if auth.store.get_setting("kami_pw_hash"):
            return JSONResponse({"error": "A senha da Kami já foi criada."}, status_code=409)
        if auth.limited(request):
            return too_many()
        if not code_ok(request, body.code):
            auth.fail(request)
            return JSONResponse({"error": "Código de configuração incorreto (veja o console do bot)."}, status_code=403)
        if len(body.password) < MIN_PASSWORD:
            return short()
        auth.store.set_setting("kami_pw_hash", hash_password(body.password))
        return kami_session(request)

    @app.post("/api/admin/kami/login")
    async def kami_login(body: KamiLoginIn, request: Request):
        if auth.limited(request):
            return too_many()
        if auth.cloud is not None and auth.local_direct(request):
            try:
                res = await call(auth, "pim_kami_login", p_password=body.password)
            except CloudNotReady:
                res = None
            except CloudError:
                return no_cloud()
            if res is not None:
                if res.get("ok"):
                    auth.kami_token = res["token"]
                    return kami_session(request)
                if res.get("code") == "rate":
                    return too_many()
                if res.get("code") == "unset":
                    return JSONResponse({"error": "A senha da Kami ainda não foi criada no Supabase "
                                                  "(rode pim_kami_set no SQL Editor)."}, status_code=409)
                auth.fail(request)
                return wrong()
        stored = auth.store.get_setting("kami_pw_hash")
        if not stored:
            return JSONResponse({"error": "A Kami ainda não criou a senha."}, status_code=409)
        if not verify_password(body.password, stored):
            auth.fail(request)
            return wrong()
        return kami_session(request)

    def denied() -> JSONResponse:
        return JSONResponse({"error": "Só a Kami (administradora) pode fazer isso."}, status_code=401)

    @app.get("/api/admin/users")
    async def admin_users(request: Request):
        if not auth.admin_ok(request):
            return denied()
        cloud, _me = await cloud_admin(request)
        if cloud:
            if not auth.kami_token:
                return denied()
            try:
                res = await call(auth, "pim_kami_users", p_token=auth.kami_token)
            except CloudError:
                return no_cloud()
            return {"users": res["users"]} if res.get("ok") else denied()
        return {"users": [{"ip": u["ip"], "role": u["role"], "hasPassword": bool(u["password_hash"]),
                           "createdAt": u["created_at"], "lastLogin": u["last_login"]} for u in auth.store.ip_users()]}

    @app.post("/api/admin/users/reset")
    async def admin_reset(body: ResetIn, request: Request):
        if not auth.admin_ok(request):
            return denied()
        if body.newPassword is None and not body.clear:
            return JSONResponse({"error": "Defina uma nova senha ou escolha limpar a atual."}, status_code=400)
        if body.newPassword is not None and len(body.newPassword) < MIN_PASSWORD:
            return short()
        missing = JSONResponse({"error": "IP não cadastrado."}, status_code=404)
        cloud, _me = await cloud_admin(request)
        if cloud:
            if not auth.kami_token:
                return denied()
            try:
                res = await call(auth, "pim_kami_reset", p_token=auth.kami_token, p_ip=body.ip,
                                 p_password=body.newPassword)
            except CloudError:
                return no_cloud()
            if not res.get("ok"):
                return missing if res.get("code") == "unknown" else denied()
            _forget(auth, body.ip)
            auth.store.set_setting(f"cloud_pass:{body.ip}", "")
        else:
            if auth.store.ip_user(body.ip) is None:
                return missing
            auth.store.ip_user_set_hash(body.ip, "" if body.newPassword is None else hash_password(body.newPassword))
            auth.store.delete_sessions_of_ip(body.ip)    # quem estava dentro precisa entrar de novo
        log.info("senha do IP %s resetada pela Kami", body.ip)
        return {"ok": True}

    @app.post("/api/admin/logout")
    async def admin_logout(request: Request):
        token = request.cookies.get("pokeidle_admin")
        if token:
            from auth import _digest
            auth.store.delete_session(_digest("admin:" + token))
        if auth.kami_token:
            try:
                await call(auth, "pim_kami_logout", p_token=auth.kami_token)
            except CloudError:
                pass                                        # a sessão do banco vence sozinha em 12 h
            auth.kami_token = None
        resp = JSONResponse({"ok": True})
        resp.delete_cookie("pokeidle_admin", path="/")
        return resp
