"""Telemetria em tempo real: snapshot das contas + servidor FastAPI.

Endpoints:
    GET /healthz          liveness (sem auth)
    GET /api/telemetry    snapshot atual (JSON)
    WS  /ws/telemetry     snapshot a cada TELEMETRY_INTERVAL_S segundos

Autenticação (auth.py): cookie de sessão (painel) ou TELEMETRY_TOKEN por
`Authorization: Bearer <token>` / `?token=` (scripts). O WebSocket usa o cookie ou `?token=`.

Nunca expõe token/proxy/device_id das contas. As rotas de gestão ficam em admin_api.py.
"""
from __future__ import annotations

from battle_pass import passe_publico
from maps import REGION_LABELS, region_of_hunt
from session_stats import hunt_is_outland
from sprite_outfit import look_of
from xp_bonus import compute as xp_bonus_of

import asyncio
import json
import os
import time
from typing import TYPE_CHECKING, Callable

from fastapi import FastAPI, Query, Request, WebSocket, WebSocketDisconnect
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse, Response

import config
import game_window
from connection import State
from game_data import ball_name, item_meta
from item_labels import display_name, is_retired, is_zmove_item, item_icon_path, item_name

if TYPE_CHECKING:
    from connection import AccountConnection

_STATUS = {
    State.ONLINE: "online",
    State.PAUSED_COOLDOWN: "paused_cooldown",
    State.BLOCKED: "blocked",
    State.BROWSER: "online",   # aberta numa janela do navegador: o painel segue mostrando XP e ouro (lidos da janela)
}  # o resto (DISCONNECTED/CONNECTING/AUTHENTICATING) -> "offline"


def _count(raw: dict, ids: set[int] | None = None) -> int:
    total = 0
    for k, v in (raw or {}).items():
        try:
            if ids is None or int(k) in ids:
                total += int(v)
        except (TypeError, ValueError):
            continue
    return total


SITE = "https://pokeidle.io"
BALL_ICONS = {1: "/assets/site/assets/ui/ball-poke.png", 2: "/assets/site/assets/ui/ball-great.png",
              3: "/img/ball-super.png", 4: "/assets/site/assets/ui/ball-ultra.png", 5: "/img/ball-beast.png"}


# Nomes em português para itens raros que o jogo envia em inglês.
PT_NAMES = {70011: "Fragmento de Chave", 70012: "Fragmento de Shiny Stone", 70013: "Fragmento de Bicicleta"}

NOT_RARE_CATEGORIES = frozenset({"stone", "heal", "revive"})


def _abs(path: str | None) -> str | None:
    if not path:
        return None
    return SITE + (path if path.startswith("/") else f"/assets/{path}")


def item_rows(c: "AccountConnection") -> list[dict]:
    """Itens da conta com nome/categoria/raro/ícone. Itens só do servidor (70xxx)
    vêm do `welcome.itensNossos`; os demais das tabelas de game_data."""
    rows = []
    for raw_id, qty in (c.estado.get("items") or {}).items():
        try:
            iid, qty = int(raw_id), int(qty)
        except (TypeError, ValueError):
            continue
        nos = c.itens_nossos.get(iid)
        if nos:
            name, cat, rare, icon = nos.get("name", item_name(iid)), nos.get("category", "special"), bool(nos.get("rare")), nos.get("icon")
        else:
            name = item_name(iid)
            cat, rare = item_meta(iid)
            icon = item_icon_path(iid)
        name = PT_NAMES.get(iid, display_name(name))
        if is_retired(name):
            continue
        if is_zmove_item(iid):
            rare = True
        if cat in NOT_RARE_CATEGORIES:  # pedras e poções não contam como raros, mesmo que o jogo marque
            rare = False
        rows.append({"id": iid, "name": name, "qty": qty, "category": cat, "rare": rare, "icon": _abs(icon)})
    rows.sort(key=lambda r: -r["qty"])
    return rows


def ball_rows(c: "AccountConnection") -> list[dict]:
    return [{"id": i, "name": n, "qty": q, "icon": _abs(BALL_ICONS.get(i))} for i, n, q in c.inventory.balls()]


def pokemon_rows(c: "AccountConnection") -> list[dict]:
    """Lista compacta de Pokémons da conta (servida sob demanda em /api/pokemons)."""
    acc_id = f"acc{c.acc.index}"
    rows = []
    for p in c.inventory.pokemons():
        ivs = p.get("ivs") or {}
        rows.append({
            "id": p.get("id"), "account": acc_id, "speciesId": p.get("speciesId"),
            "name": p.get("nome"), "types": p.get("tipos") or [], "level": p.get("level"),
            "shiny": bool(p.get("shiny")), "quality": p.get("quality"), "power": p.get("poder"),
            "grade": p.get("nota"), "slot": p.get("slot"), "ivTotal": sum(v for v in ivs.values() if isinstance(v, (int, float))),
            "caughtAt": p.get("caughtAt"), "looktype": look_of(p), "potency": p.get("potencia"),
            "active": p.get("id") is not None and p.get("id") == c.estado.get("activeId"),
        })
    return rows


ATLAS_TTL_S = 300   # curto: o jogo troca o atlas a cada atualização e posições velhas + imagem nova embaralham os retratos


def atlas_payload(j: dict) -> dict:
    """Índice de retratos do jogo. A imagem sempre leva `?v=<versão>`: sem isso o navegador reaproveita a
    imagem antiga (cache de horas) com as posições novas."""
    image = j.get("image") or "/assets/site/assets/maps/marker-atlas.png"
    version = str(j.get("version") or "")
    if version and "v=" not in image:
        image += ("&" if "?" in image else "?") + "v=" + version
    return {"cell": j.get("cell", 64), "cols": j.get("cols", 16), "rows": j.get("rows", 1),
            "version": version, "image": SITE + image, "slots": j.get("slots", {})}


def equipped_rows(c: "AccountConnection") -> dict:
    """Poção e Ball equipadas no momento (com quantidade), p/ os cards do dashboard."""
    from shop import KNOWN_POTION_IDS  # evita ciclo em import-time

    est = c.estado
    pk = c.hunt.active_pokemon()
    auto = est.get("automation") or {}

    held = pk.get("heldItemId") if pk else None
    # A automação do jogo é a verdade (o jogador pode trocar a poção lá): só cai na escolha guardada se ela vier vazia.
    potion_id = next((i for i in auto.get("potionIds", []) if i in KNOWN_POTION_IDS), None)
    potion_id = potion_id or c.acc.potion_id or (held if held in KNOWN_POTION_IDS else None)
    potion = None
    if potion_id is not None:
        nos = c.itens_nossos.get(potion_id) or {}
        icon = nos.get("icon") or item_icon_path(potion_id)
        potion = {"id": potion_id, "name": nos.get("name") or item_name(potion_id),
                  "qty": int((est.get("items") or {}).get(str(potion_id), 0) or 0), "icon": _abs(icon)}

    ball_id = c.acc.ball_id or next(iter(auto.get("ballIds", [])), None) or next(iter(c.acc.ball_priority), None)
    ball = None
    if ball_id is not None:
        ball = {"id": ball_id, "name": ball_name(ball_id),
                "qty": int((est.get("balls") or {}).get(str(ball_id), 0) or 0), "icon": _abs(BALL_ICONS.get(ball_id))}
    # Opções do seletor do card (clicar na poção/bola): todas as poções e bolas do jogo, com o estoque da conta.
    def _potion_opt(i: int) -> dict:
        nos = c.itens_nossos.get(i) or {}
        return {"id": i, "name": nos.get("name") or item_name(i),
                "qty": int((est.get("items") or {}).get(str(i), 0) or 0), "icon": _abs(nos.get("icon") or item_icon_path(i))}

    options = {
        "potion": [_potion_opt(i) for i in sorted(KNOWN_POTION_IDS)],
        "ball": [{"id": i, "name": ball_name(i), "qty": int((est.get("balls") or {}).get(str(i), 0) or 0),
                  "icon": _abs(BALL_ICONS.get(i))} for i in sorted(BALL_ICONS)],
    }
    return {"potion": potion, "ball": ball, "options": options}


def _live_proxy(c):
    """O proxy que a conta está usando agora (o reserva, se o principal caiu)."""
    return getattr(c, "proxy", None) or getattr(c.acc, "proxy", None)


def _pending_hunt(c: "AccountConnection") -> dict | None:
    slug = c.pending_hunt
    if not slug:
        return None
    name = next((h.get("nome") for h in c.hunts if isinstance(h, dict) and h.get("slug") == slug), None)
    return {"slug": slug, "name": name or slug}


def _map_info(c: "AccountConnection", slug: str | None) -> dict | None:
    """Mapa onde a conta caça (região) e, em Outland, o nível dela. O painel mostra isso no card."""
    hunt = next((h for h in c.hunts if isinstance(h, dict) and h.get("slug") == slug), None)
    region = region_of_hunt(hunt)
    if region is None:
        return None
    info: dict = {"region": region, "label": REGION_LABELS.get(region) or region.capitalize(), "outland": None}
    if region == "outland":
        t = c.outland_tier()
        info["outland"] = {"tier": t["tier"], "label": t["rotulo"], "mult": t["mult"]}
        info["label"] = t["rotulo"]
    return info


def account_snapshot(c: "AccountConnection") -> dict:
    from inventory import POTION_NAMES  # evita ciclo em import-time

    est = c.estado
    pk = c.hunt.active_pokemon()
    s = c.hunt.session
    inv = c.inventory
    summary = inv.pokemon_summary()
    slug = s.slug if s else est.get("huntSlug")
    outland = hunt_is_outland(c.hunts, slug)
    rates = s.stable_rates() if s else None
    return {
        "id": f"acc{c.acc.index}",
        "nick": c.acc.nick,
        "level": est.get("level") or 0,
        "status": _STATUS.get(c.state, "offline"),
        "state": c.state.value,  # estado detalhado, p/ debug
        "blocked": c.block,      # {kind, detail} quando o jogo recusou a conta
        "lastReason": c.last_reason,
        "reconnect": c.reconnect_notice(),   # {text, since, until}: aviso de queda e reconexão automática (30 s)
        "browserOpen": game_window.is_open(c.acc.index),     # janela do jogo aberta no computador
        "supplyAlert": c.shop.alert,                          # falta de ouro/recusa na reposição
        "pokedex": c.pokedex.card() if getattr(c, "pokedex", None) is not None else None,
        "bestiary": c.bestiary.card() if getattr(c, "bestiary", None) is not None else None,
        "activities": c.activities.card() if getattr(c, "activities", None) is not None else None,
        "pokemon": {
            "name": pk.get("nome", "?"),
            "hp": pk.get("hp", 0),
            "maxHp": pk.get("maxHp", 0),
            "level": pk.get("level"),
            "xp": {"atual": pk.get("xp"), "nivel": pk.get("xpNivel"), "proximo": pk.get("xpProximo")},
            "looktype": look_of(pk),
            "shiny": bool(pk.get("shiny")),
        } if pk else None,
        "xpPerHour": round(rates[0]) if rates else 0,
        "goldPerHour": round(rates[1]) if rates else 0,
        "ratesReady": rates is not None,     # False no 1º minuto da hunt: o painel mostra "medindo"
        "xp": {"atual": est.get("xp"), "nivel": est.get("xpNivel"), "proximo": est.get("xpProximo")},
        "hunt": {"slug": s.slug, "kills": s.kills, "minutes": round(s.elapsed_h * 60, 1)} if s else None,
        "vip": (est.get("loja") or {}).get("vipAte", 0) > (est.get("servidorAgora") or 0),
        "proxy": getattr(getattr(c.acc, "proxy", None), "scheme", None),
        "proxyName": getattr(_live_proxy(c), "name", "") or getattr(_live_proxy(c), "host", None),
        "proxyBackup": bool(getattr(c, "on_backup", False)),
        "xpBonus": xp_bonus_of(est, c.market.server_now_ms()),     # a tag do cartão: só o bônus em %, nunca o XP/h
        "huntName": s.nome if s else None,
        "map": _map_info(c, slug),
        "pass": passe_publico(est.get("passe")),
        # Em combate a conta não troca de hunt: tempo restante e a hunt que está na fila (se houver).
        "combatLockMs": c.combat_lock_ms(),
        "huntPending": _pending_hunt(c),
        "session": {
            "startedAt": int(c.session_started * 1000) if c.session_started else None,
            "items": dict(c.session_items.gained),
            "drops": [{**d, "icon": _abs(d["icon"])} for d in c.drops.rows()],
            "shinies": {"seen": c.shinies.seen, "captured": c.shinies.captured},
            "outland": outland,   # o painel mostra shinies fora de Outland e itens raros em Outland
        },
        "equipped": equipped_rows(c),
        "route": c.route.status() if c.route is not None else None,
        "automation": _automation_public(est.get("automation")),
        "autoEvolve": c.autoevo.card()["on"] if getattr(c, "autoevo", None) is not None else False,
        "focus": c.antiwipe.card() if getattr(c, "antiwipe", None) is not None else None,
        "huntMode": c.huntmode.config()["mode"] if getattr(c, "huntmode", None) is not None else "off",
        "huntRev": c.huntmode.rev if getattr(c, "huntmode", None) is not None else 0,   # muda a cada troca de modo
        "huntStatus": c.huntmode.status() if getattr(c, "huntmode", None) is not None else None,
        "tower": _tower_public(getattr(c, "towerraid", None)),
        "topCatch": c.topcatch.badge() if getattr(c, "topcatch", None) is not None else None,
        "restock": {
            "potion": {"on": bool(c.acc.auto_potion), "min": c.acc.potion_restock_threshold, "qty": c.acc.potion_restock_qty,
                       "max": c.acc.potion_restock_max},
            "ball": {"on": bool(c.acc.auto_ball_restock), "min": c.acc.ball_restock_threshold, "qty": c.acc.ball_restock_qty,
                     "max": c.acc.ball_restock_max},
            "revive": {"on": bool(c.acc.auto_revive_restock), "min": c.acc.revive_restock_threshold, "qty": c.acc.revive_restock_max,
                       "max": c.acc.revive_restock_max},
        },
        "returnToHunt": bool(c.return_to_hunt and c.return_to_hunt.enabled()),
        # Perfil de Hunt "Nenhum", pausa por desistência (hora em que acaba, ms) e a Prey que está sendo caçada.
        "huntOff": bool(c.control and c.control.off),
        "sellAlerts": c.autosell.sell_alerts() if getattr(c, "autosell", None) is not None else [],
        "huntPauseUntil": c.control.pause_until_ms() if c.control else None,
        "huntPauseKind": c.control.pause_kind() if c.control else None,
        "inCenter": bool(est.get("noCentro")),                # parado no Centro Pokémon: não caça nada
        "prey": c.prey.badge() if getattr(c, "prey", None) is not None else None,
        "gold": est.get("gold") or 0,
        "gems": est.get("orbs") or 0,
        "diamonds": est.get("diamonds") or 0,
        "potions": _count(est.get("items"), set(POTION_NAMES)),
        "balls": _count(est.get("balls")),
        "captured": {
            "session": c.captures.counts()["total"],
            "p4": c.captures.counts()["p4"],
            "good": c.captures.counts()["good"],          # nota acima de 4
            "p5": c.captures.counts()["p5"],
            "top": c.captures.counts()["top"],            # nota máxima (8,5 ou mais)
            "alert": c.captures.counts()["alert"],        # o que bateu em "Captura e avisos" (espécie, Shiny, P4+, nota)
            "failed": c.balls.failed,
            "total": summary["total"],
            "shiny": summary["shiny"],
        },
        "inventory": {
            "balls": ball_rows(c),
            "items": item_rows(c),
            "pokedexSpecies": inv.pokedex_species_count(),
        },
    }


def _tower_public(tower) -> dict | None:
    """A próxima Torre da conta, para o card."""
    if tower is None:
        return None
    floor = tower._floor["andar"] if getattr(tower, "_floor", None) else None
    return {**tower.schedule(), "target": tower.config()["target"], "busy": bool(getattr(tower.conn, "tower_busy", False)),
            "floor": floor or None, "done": tower.done_today()}


def _automation_public(auto) -> dict:
    """Só as opções do jogo que o painel edita (poção por HP, Revive, modos de bola, voltar à hunt, venda)."""
    auto = auto if isinstance(auto, dict) else {}
    hp = auto.get("hpLimiar")
    return {"autoPotion": bool(auto.get("autoPotion")),
            "hpLimiar": float(hp) if isinstance(hp, (int, float)) else None,
            "autoRevive": bool(auto.get("autoRevive")),
            "autoBallAteCapturar": bool(auto.get("autoBallAteCapturar")),
            "autoBallSemParar": bool(auto.get("autoBallSemParar")),
            "autoVoltarHunt": bool(auto.get("autoVoltarHunt")),
            "autoVendaDepot": auto.get("autoVendaDepot") is True,
            "reviveIds": [i for i in (auto.get("reviveIds") or []) if i in (205, 206)]}


def build_snapshot(conns: "list[AccountConnection]") -> dict:
    return {
        "type": "snapshot",
        "ts": int(time.time() * 1000),
        "accounts": [account_snapshot(c) for c in conns],
    }


HEARTBEAT_S = 4.0         # sem mudança nenhuma, manda só o relógio (~100 bytes); o indicador "Ao vivo" do painel exige < 5 s
HIDDEN_INTERVAL_S = 5.0   # com a aba oculta o painel só precisa de uma atualização de vez em quando


def delta_message(snap: dict, last: dict[str, dict], last_order: list[str]) -> tuple[dict, dict[str, dict], list[str], bool]:
    """Compara o snapshot novo com o último enviado e devolve (mensagem, novo 'último', nova ordem, houve mudança).
    A primeira mensagem (nada enviado ainda) leva tudo; depois cada conta leva só as chaves que mudaram."""
    order = [a["id"] for a in snap["accounts"]]
    accounts: list[dict] = []
    for a in snap["accounts"]:
        prev = last.get(a["id"])
        if prev is None:
            accounts.append(a)
        else:
            diff = {k: v for k, v in a.items() if prev.get(k) != v}
            if diff:
                accounts.append({"id": a["id"], **diff})
    msg = {"type": "snapshot", "ts": snap["ts"], "order": order, "delta": bool(last), "accounts": accounts}
    return msg, {a["id"]: a for a in snap["accounts"]}, order, bool(accounts) or order != last_order


_CSP = ("default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline' https://fonts.googleapis.com; "
        "font-src 'self' https://fonts.gstatic.com data:; img-src 'self' data: blob: https://pokeidle.io; "
        "connect-src 'self' ws: wss:; worker-src 'self'; manifest-src 'self'; object-src 'none'; "
        "base-uri 'self'; form-action 'self'; frame-ancestors 'none'")
_SECURITY_HEADERS = {
    "Content-Security-Policy": _CSP,
    "Cross-Origin-Opener-Policy": "same-origin",
}  # nosniff, Referrer-Policy, HSTS e X-Frame-Options já vêm do Caddy (não duplicar)


# O worker da "Melhor hunt" roda o motor de um site de terceiros (PokéIdle Hub). Esta CSP, entregue com o próprio
# arquivo do worker, só deixa esse código falar com o Hub: ele não alcança a nossa API nem outros sites.
HUNT_HUB = "https://pokeidleguide.io"
_WORKER_CSP = f"default-src 'none'; script-src {HUNT_HUB}; connect-src {HUNT_HUB}"
_WORKER_PATH = "/hunt-worker.js"
# Substitui o service worker no app: apaga o cache antigo e se desinstala.
_SW_OFF = """self.addEventListener("install", () => self.skipWaiting());
self.addEventListener("activate", (e) => e.waitUntil(
  caches.keys().then((k) => Promise.all(k.map((n) => caches.delete(n)))).then(() => self.registration.unregister())
));
"""


def _ws_origin_ok(ws: WebSocket) -> bool:
    """Bloqueia WebSocket iniciado por outro site (CSWSH): a origem precisa ser o próprio host."""
    origin = ws.headers.get("origin")
    if not origin:
        return True  # clientes que não são navegador (scripts com token) não enviam Origin
    from urllib.parse import urlparse
    return urlparse(origin).netloc == ws.headers.get("host", "")


def create_app(
    conns: "list[AccountConnection] | Callable[[], list[AccountConnection]]",
    auth,
    interval: float = 1.0,
    cors_origins: list[str] | None = None,
    manager=None,
    store=None,
    updater=None,
    core=None,
) -> FastAPI:
    """`conns` pode ser uma lista fixa ou uma função (contas mudam em tempo de execução).
    `auth` (auth.Auth) protege tudo. Com `manager` e `store`, registra as rotas de gestão (admin_api.py)."""
    get_conns = conns if callable(conns) else (lambda: conns)
    app = FastAPI(title="Pokeidle Manager Telemetry", docs_url=None, redoc_url=None, openapi_url=None)

    @app.middleware("http")
    async def security_headers(request: Request, call_next):
        resp = await call_next(request)
        for k, v in _SECURITY_HEADERS.items():
            resp.headers.setdefault(k, v)
        if request.url.path == _WORKER_PATH:
            resp.headers["Content-Security-Policy"] = _WORKER_CSP
        if request.url.path.startswith("/api/"):
            resp.headers.setdefault("Cache-Control", "no-store")
        elif os.getenv("POKEIDLE_DESKTOP") == "1" and not request.url.path.startswith("/assets/"):
            resp.headers["Cache-Control"] = "no-cache"          # confere se o arquivo mudou antes de usar
        return resp
    if cors_origins:
        app.add_middleware(CORSMiddleware, allow_origins=cors_origins,
                           allow_methods=["GET", "POST", "PATCH", "PUT", "DELETE"],
                           allow_headers=["Authorization", "Content-Type"])

    from auth import register_auth_routes

    register_auth_routes(app, auth)

    @app.get("/healthz")
    async def healthz():
        return {"ok": True}

    @app.get("/api/telemetry")
    async def telemetry(request: Request, tok: str | None = Query(None, alias="token")):
        if (denied := auth.read_guard(request, tok)):
            return denied
        return build_snapshot(get_conns())

    atlas_cache: dict = {}

    @app.get("/api/sprite-atlas")
    async def sprite_atlas():
        """Proxy (com cache de 1h) do índice de retratos do jogo: o site não envia CORS."""
        import aiohttp

        if atlas_cache.get("exp", 0) < time.time():
            try:
                async with aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=15)) as s:
                    async with s.get(f"{SITE}/assets/site/assets/maps/marker-atlas.json") as r:
                        j = json.loads(await r.text())
            except (aiohttp.ClientError, asyncio.TimeoutError, ValueError):
                if "data" not in atlas_cache:
                    return JSONResponse({"error": "atlas indisponível"}, status_code=502)
                atlas_cache["exp"] = time.time() + 60   # mantém o último bom e tenta de novo logo
            else:
                atlas_cache.update(exp=time.time() + ATLAS_TTL_S, data=atlas_payload(j))
        return JSONResponse(atlas_cache["data"], headers={"Cache-Control": f"max-age={ATLAS_TTL_S}"})

    @app.get("/api/pokemons")
    async def pokemons(request: Request, tok: str | None = Query(None, alias="token"),
                       account: str | None = None):
        if (denied := auth.read_guard(request, tok)):
            return denied
        rows: list[dict] = []
        for c in get_conns():
            if account in (None, "", f"acc{c.acc.index}"):
                rows.extend(pokemon_rows(c))
        return {"ts": int(time.time() * 1000), "pokemons": rows}

    @app.post("/api/sell-depot")
    async def sell_depot(request: Request, tok: str | None = Query(None, alias="token"),
                          account: str | None = None):
        """Vende o Depot (shop.sellAllPokemons, spec do protocolo §17) de uma conta
        ou de todas. AÇÃO IRREVERSÍVEL no jogo — a confirmação ao usuário é feita
        no dashboard antes desta chamada; aqui só se executa o comando."""
        if (denied := auth.guard(request, tok)):  # ação: exige login mesmo sem senha exigida nas leituras
            return denied
        targets = [c for c in get_conns() if account in (None, "", f"acc{c.acc.index}")]
        if not targets:
            return JSONResponse({"error": "conta não encontrada"}, status_code=404)

        async def _sell_one(c: "AccountConnection") -> dict:
            acc_id = f"acc{c.acc.index}"
            try:
                r = await c.shop.sell_all_pokemons()
                return {"account": acc_id, "nick": c.acc.nick, "ok": True, **r}
            except RuntimeError as e:
                return {"account": acc_id, "nick": c.acc.nick, "ok": False, "error": str(e)}

        results = await asyncio.gather(*(_sell_one(c) for c in targets))
        return {"results": results}

    @app.websocket("/ws/telemetry")
    async def ws_telemetry(ws: WebSocket, tok: str | None = Query(None, alias="token")):
        if not _ws_origin_ok(ws) or (auth.required() and not auth.check_ws(ws)):
            await ws.close(code=4401)  # antes do accept => HTTP 403 no handshake
            return
        await ws.accept()
        hidden = asyncio.Event()      # o navegador avisa quando a aba some (só vale no modo economia)
        wake = asyncio.Event()        # acorda o laço na hora quando a aba volta

        async def listen() -> None:
            try:
                while True:
                    msg = await ws.receive_json()
                    if isinstance(msg, dict) and msg.get("type") == "visibility":
                        (hidden.set if msg.get("hidden") else hidden.clear)()
                        wake.set()
            except (WebSocketDisconnect, RuntimeError, ValueError):
                pass

        listener = asyncio.create_task(listen())
        last: dict[str, dict] = {}    # modo economia: último estado enviado por conta; só o que mudou vai de novo
        last_order: list[str] = []
        last_sent = 0.0
        force = False
        try:
            while not listener.done():
                eco = config.economy_mode()
                snap = build_snapshot(get_conns())
                if not eco:
                    # Padrão: o estado completo a cada `interval`, como sempre foi.
                    last, last_order = {}, []
                    await ws.send_json({**snap, "economy": False})
                    await asyncio.sleep(interval)
                    continue
                msg, last, last_order, changed = delta_message(snap, last, last_order)
                now = time.monotonic()
                if changed or force or now - last_sent >= HEARTBEAT_S:   # sem mudança: só a batida, para o painel saber que está vivo
                    await ws.send_json({**msg, "economy": True})
                    last_sent = now
                wake.clear()
                force = False
                try:
                    await asyncio.wait_for(wake.wait(), timeout=max(interval, HIDDEN_INTERVAL_S) if hidden.is_set() else interval)
                    force = True      # a aba voltou (ou foi ocultada): confirma o estado na hora
                except asyncio.TimeoutError:
                    pass
        except (WebSocketDisconnect, RuntimeError):
            pass
        finally:
            listener.cancel()

    if manager is not None and store is not None:
        from admin_api import register_admin_routes
        register_admin_routes(app, manager, store, auth)
        from market_api import register_market_routes
        register_market_routes(app, manager, store, auth)
        from actions_api import register_action_routes
        register_action_routes(app, manager, store, auth)
        from routes_api import register_route_routes
        register_route_routes(app, manager, store, auth)
        from focus_api import register_focus_routes
        register_focus_routes(app, manager, store, auth)
        from evolve_api import register_evolve_routes
        register_evolve_routes(app, manager, auth)
        from towerraid_api import register_towerraid_routes
        register_towerraid_routes(app, manager, auth)
        from hunt_mode_api import register_huntmode_routes
        register_huntmode_routes(app, manager, auth)
        from logs_api import register_log_routes
        register_log_routes(app, manager, auth)
        from marketsell_api import register_marketsell_routes
        register_marketsell_routes(app, manager, auth)
        from capture_filter_api import register_capture_filter_routes
        register_capture_filter_routes(app, manager, auth)
        from profiles_api import register_profile_routes
        register_profile_routes(app, manager, store, auth)
        from sales_api import register_sales_routes
        register_sales_routes(app, manager, store, auth)
        from item_log_api import register_item_log_routes
        register_item_log_routes(app, manager, store, auth)
        from prey_api import register_prey_routes
        register_prey_routes(app, manager, auth)
        from activity_api import register_activity_routes
        register_activity_routes(app, manager, store, auth)
        from chat_api import register_chat_routes
        register_chat_routes(app, manager, auth)
        from pvp_api import register_pvp_routes
        register_pvp_routes(app, manager, store, auth)
        from boss_api import register_boss_routes
        register_boss_routes(app, manager, store, auth)
        from pvp_team_api import register_pvp_team_routes
        register_pvp_team_routes(app, manager, auth)
        from pokemon_sheet_api import register_pokemon_sheet_routes
        register_pokemon_sheet_routes(app, manager, auth)
        from sprite_outfit import register_sprite_routes
        register_sprite_routes(app, auth)
    if updater is not None:
        from updater import register_update_routes
        register_update_routes(app, updater, auth)
    if core is not None:
        from core_api import register_core_routes
        register_core_routes(app, core, auth)

    desktop = os.getenv("POKEIDLE_DESKTOP") == "1"
    if desktop:
        # No app, o cache do PWA só atrapalharia: depois de atualizar, a tela antiga continuaria aparecendo.
        @app.get("/sw.js")
        async def no_service_worker():
            return Response(_SW_OFF, media_type="application/javascript", headers={"Cache-Control": "no-store"})

    # Dashboard estático (build do Vite) na raiz; rotas /api e /ws acima têm prioridade.
    web_dir = os.getenv("WEB_DIR") or os.path.join(os.path.dirname(os.path.abspath(__file__)), "web_dist")
    if os.path.isdir(web_dir):
        from fastapi.staticfiles import StaticFiles
        app.mount("/", StaticFiles(directory=web_dir, html=True), name="web")

    return app
