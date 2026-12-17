"""Ações do painel sobre as contas: trocar de hunt, trocar poção/bola e o catálogo do mapa.

Tudo exige login no painel (ou o TELEMETRY_TOKEN), como em admin_api.py. Os comandos usam só frames
já confirmados do protocolo: `hunt.select` (docs/02) e `auto.set` (docs/04).
"""
from __future__ import annotations

import asyncio
import json
import time
from dataclasses import replace
from typing import TYPE_CHECKING, Literal

from fastapi import FastAPI, Query, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field

from anti_wipe import pokemon_view, team_of
import drop_table
from auth import Auth
from connection import AccountConnection
from game_data import BALL_NAMES
from shop import BUYABLE_BALL_IDS, KNOWN_POTION_IDS
from store import Store

if TYPE_CHECKING:
    from manager import AccountManager

SITE = "https://pokeidle.io"
HUNT_CONFIRM_TIMEOUT_S = 6.0   # o jogo confirma a troca com batalha.ev[].k == "hunt"
PASS_CLAIM_TIMEOUT_S = 6.0      # o jogo confirma o resgate do passe com {"t": "passe", "resgate": ...}


class HuntIn(BaseModel):
    slug: str


class OutlandTierIn(BaseModel):
    tier: int


class EquipIn(BaseModel):
    kind: Literal["ball", "potion"]
    id: int


class AutomationIn(BaseModel):
    """Opções do próprio jogo (`estado.automation`). `hpLimiar` é fração: 0,4 = usar poção com HP ≤ 40%."""
    autoPotion: bool | None = None
    hpLimiar: float | None = Field(None, ge=0.05, le=0.95)
    autoRevive: bool | None = None
    autoBallAteCapturar: bool | None = None   # "Lançar até capturar" (VIP no jogo)
    autoBallSemParar: bool | None = None      # "Lançar sem parar" (VIP no jogo)
    autoVoltarHunt: bool | None = None        # "Voltar à hunt ao morrer/resetar" (nativo do jogo)
    reviveIds: list[Literal[205, 206]] | None = Field(None, min_length=1, max_length=2)  # Revive / Max Revive


class AutoSellIn(BaseModel):
    on: bool


def hunt_catalog(conn: AccountConnection) -> list[dict]:
    """`welcome.hunts` da conta, só com os campos que o mapa usa."""
    out = []
    for h in conn.hunts:
        if not isinstance(h, dict) or not h.get("slug"):
            continue
        entry = {
            "slug": h["slug"], "nome": h.get("nome") or h["slug"], "area": h.get("area") or "kanto",
            "nivel": h.get("nivel") or 0, "regiao": h.get("regiao"), "pixel": h.get("pixel"),
            "looktype": h.get("looktype"), "totalSpawns": h.get("totalSpawns") or 0,
            "especies": [{"pokeId": e.get("pokeId"), "nome": e.get("nome"), "pontos": e.get("pontos", 0)}
                         for e in h.get("especies") or [] if isinstance(e, dict)],
        }
        if (egg := drop_table.egg_fragment_drop(entry)):
            entry["drops"] = [egg]
        out.append(entry)
    return out


# Variantes Outland (#2001+): o nome é "<prefixo> <espécie base>" e elas herdam o sprite da base.
OUTLAND_MIN, OUTLAND_MAX = 2001, 2059
OUTLAND_LEGACY_MIN, OUTLAND_LEGACY_MAX = 10501, 10548   # faixa antiga do espelho: normaliza para 2001+
ORRE_MIN, ORRE_MAX = 13000, 14000                        # clones de Orre (#13000 + dex): sprite do nacional
OUTLAND_PREFIXES = (
    "Brave ", "Tribal ", "Ancient ", "War ", "Furious ", "Charged ", "Magnetic ", "Evil ", "Freezing ", "Psy ",
    "Heavy ", "Milch-", "Roll ", "Hard ", "Brute ", "Enraged ", "Dark ", "Trickmaster ", "Banshee ",
    "Taekwondo ", "Enigmatic ", "Magma ", "Toxic ",
)
CATALOG_FILES = ("creatures.json", "creatures-novos.json", "creatures-outland-novos.json", "creatures-formas.json")


def merge_creatures(parts: list[dict], lab: dict | None = None) -> list[dict]:
    """Junta os arquivos de espécies do jogo como o cliente oficial faz: lista única, normaliza o Outland antigo,
    aplica os looktypes do lab e faz Orre e Outland herdarem o sprite da espécie base. Devolve as espécies completas."""
    creatures: list[dict] = []
    for p in parts:
        creatures.extend(c for c in (p or {}).get("creatures", []) if isinstance(c, dict) and c.get("pokeId") is not None)
    creatures = [dict(c) for c in creatures]
    for c in creatures:
        if OUTLAND_LEGACY_MIN <= int(c["pokeId"]) < OUTLAND_LEGACY_MAX:
            c["pokeId"] = int(c["pokeId"]) - (OUTLAND_LEGACY_MIN - OUTLAND_MIN)
    by_id: dict[int, dict] = {}
    for c in creatures:
        by_id.setdefault(int(c["pokeId"]), c)
    for patch in (lab or {}).get("patches", []):
        c = by_id.get(patch.get("pokeId"))
        if c is not None and patch.get("looktype"):
            c["looktype"] = patch["looktype"]
    by_name = {str(c.get("name", "")).lower(): c for c in creatures if int(c["pokeId"]) <= 1025}
    for c in creatures:
        pid = int(c["pokeId"])
        base = None
        if ORRE_MIN <= pid < ORRE_MAX:
            base = by_id.get(pid - ORRE_MIN)
        elif OUTLAND_MIN <= pid < OUTLAND_MAX:
            name = str(c.get("name", "")).strip()
            for pre in OUTLAND_PREFIXES:
                if name.startswith(pre):
                    name = name[len(pre):]
                    break
            base = by_name.get(name.lower())
        if base is not None and (base.get("looktype") or 0) > 1:
            c["looktype"] = base["looktype"]
    return drop_table.apply_loot(creatures)


def merge_catalog(parts: list[dict], lab: dict | None = None) -> dict:
    """O mesmo catálogo, no formato compacto que o navegador baixa."""
    return compact_creatures({"creatures": merge_creatures(parts, lab)})


CATALOG_TTL_S = 3600
_catalog: dict = {}


async def load_catalog() -> dict | None:
    """Baixa (cache de 1 h) os arquivos de espécies do jogo. Devolve {"compact": {...}, "full": {pokeId: espécie}}
    ou None se o site não respondeu e não há cópia anterior."""
    if _catalog.get("exp", 0) > time.time():
        return _catalog
    import aiohttp

    async def fetch(s, name: str):
        try:
            async with s.get(f"{SITE}/assets/{name}") as resp:
                return json.loads(await resp.text()) if resp.status == 200 else None
        except (aiohttp.ClientError, asyncio.TimeoutError, ValueError):
            return None  # arquivo opcional: o catálogo fica só com o que veio

    async with aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=30)) as s:
        *parts, lab = await asyncio.gather(*(fetch(s, n) for n in (*CATALOG_FILES, "creatures-sprites-lab.json")))
    if not parts[0]:
        return _catalog or None
    full = merge_creatures(parts, lab)
    _catalog.update(exp=time.time() + CATALOG_TTL_S, compact=compact_creatures({"creatures": full}),
                    full={int(c["pokeId"]): c for c in full})
    return _catalog


def compact_creatures(raw: dict) -> dict:
    """creatures.json do jogo -> {pokeId: {n: nome, t: [tipos], l: [drops], lk: looktype}} (leve para o navegador)."""
    out: dict[str, dict] = {}
    for c in raw.get("creatures", []):
        if not isinstance(c, dict) or c.get("pokeId") is None:
            continue
        types = [t for t in (c.get("type1"), c.get("type2")) if t]
        loot = [drop_table.view(l) for l in c.get("loot") or [] if isinstance(l, dict) and l.get("name")]
        out[str(c["pokeId"])] = {"n": c.get("name"), "t": types, "l": loot, "lk": c.get("looktype")}
    return out


LEAD_WAIT_S = 3.0           # o jogo pede 3 s entre trocas enquanto o Pokémon atual ainda luta
LEVEL_SLACK = 5             # o Pokémon pode passar o nível do treinador em até 5 (shared/pokemon-nivel-treinador.mjs)


def can_use(trainer_level: int, pokemon: dict) -> bool:
    return bool(pokemon.get("starter")) or (pokemon.get("level") or 0) <= trainer_level + LEVEL_SLACK


class LeadIn(BaseModel):
    pokemonId: int | str


def register_action_routes(app: FastAPI, manager: "AccountManager", store: Store, auth: Auth) -> None:
    def guard(request: Request, tok: str | None):
        return auth.guard(request, tok)

    def conn_of(acc_id: int) -> AccountConnection | None:
        return manager.get(acc_id)

    lead_asked: dict[int, float] = {}

    @app.get("/api/accounts/{acc_id}/team")
    async def team(acc_id: int, request: Request, tok: str | None = Query(None, alias="token")):
        """A equipe da conta, para trocar o líder pela foto do cartão."""
        if (r := guard(request, tok)):
            return r
        conn = conn_of(acc_id)
        if conn is None:
            return JSONResponse({"error": "conta não encontrada ou desligada"}, status_code=404)
        active, level = conn.estado.get("activeId"), int(conn.estado.get("level") or 0)
        return {"team": [{**pokemon_view(p), "active": p.get("id") == active, "usable": can_use(level, p)}
                         for p in team_of(conn.estado)]}

    @app.post("/api/accounts/{acc_id}/lead")
    async def lead(acc_id: int, body: LeadIn, request: Request, tok: str | None = Query(None, alias="token")):
        """Troca o Pokémon líder (o `team.active` do jogo, com as mesmas recusas do cliente oficial)."""
        if (r := guard(request, tok)):
            return r
        conn = conn_of(acc_id)
        if conn is None:
            return JSONResponse({"error": "conta não encontrada ou desligada"}, status_code=404)
        if not conn.can_send:
            return JSONResponse({"error": "A conta está offline."}, status_code=409)
        level = int(conn.estado.get("level") or 0)
        mons = team_of(conn.estado)
        chosen = next((p for p in mons if p.get("id") == body.pokemonId), None)
        if chosen is None:
            return JSONResponse({"error": "Esse Pokémon não está na equipe."}, status_code=409)
        if not can_use(level, chosen):
            return JSONResponse({"error": f"O nível dele está alto demais para o seu treinador (nível {level})."},
                                status_code=409)
        current = next((p for p in mons if p.get("id") == conn.estado.get("activeId")), None)
        if body.pokemonId != conn.estado.get("activeId"):
            wait = LEAD_WAIT_S - (time.monotonic() - lead_asked.get(acc_id, float("-inf")))
            if wait > 0 and current and (current.get("hp") or 0) > 0 and can_use(level, current):
                return JSONResponse({"error": f"Espere {int(wait) + 1} segundo(s) para trocar de novo."},
                                    status_code=429)
            lead_asked[acc_id] = time.monotonic()
        await conn.hunt._ws.send(json.dumps({"t": "team.active", "pokemonId": body.pokemonId}))
        # Troca de propósito: se a conta tem um Pokémon principal definido, o escolhido passa a ser ele. Sem isso a
        # guarda do principal desfaria a escolha da pessoa e devolveria a liderança ao antigo. Não inventa principal:
        # quem nunca definiu um continua sem guarda.
        if isinstance(body.pokemonId, int):
            for setting in (f"lead_id:{acc_id}", f"focus_id:{acc_id}"):
                if store.get_setting(setting).strip():
                    store.set_setting(setting, str(body.pokemonId))
        return {"ok": True}

    @app.get("/api/hunts")
    async def hunts(request: Request, tok: str | None = Query(None, alias="token"), account: str | None = None):
        if (r := guard(request, tok)):
            return r
        conns = manager.connections()
        pick = next((c for c in conns if f"acc{c.acc.index}" == account), None) if account else None
        pick = pick or next((c for c in conns if c.hunts), None)
        if pick is None:
            return {"account": None, "level": 0, "current": None, "hunts": []}
        s = pick.hunt.session
        return {"account": f"acc{pick.acc.index}", "level": pick.estado.get("level") or 0,
                "current": s.slug if s else pick.estado.get("huntSlug"), "hunts": hunt_catalog(pick),
                "outland": {"tiers": pick.outland_tiers, "tier": pick.outland_tier()["tier"]}}

    @app.get("/api/creatures")
    async def creatures(request: Request, tok: str | None = Query(None, alias="token")):
        """creatures.json do jogo (tipos e loot), com cache de 1h: o site não envia CORS."""
        if (r := guard(request, tok)):
            return r
        cat = await load_catalog()
        if cat is None:
            return JSONResponse({"error": "não consegui baixar os dados do jogo"}, status_code=502)
        return JSONResponse(cat["compact"], headers={"Cache-Control": "max-age=3600"})

    @app.post("/api/accounts/{acc_id}/hunt")
    async def select_hunt(acc_id: int, body: HuntIn, request: Request, tok: str | None = Query(None, alias="token")):
        if (r := guard(request, tok)):
            return r
        conn = conn_of(acc_id)
        if conn is None:
            return JSONResponse({"error": "conta não encontrada ou desligada"}, status_code=404)
        if not conn.can_send:
            return JSONResponse({"error": "A conta está offline."}, status_code=409)
        if conn.tower_busy:
            return JSONResponse({"error": "Pokémon na Torre: espere a Torre acabar para trocar de hunt."}, status_code=409)
        if body.slug not in {h.get("slug") for h in conn.hunts if isinstance(h, dict)}:
            return JSONResponse({"error": "Hunt desconhecida para esta conta."}, status_code=400)
        # Em combate o jogo recusa a troca: entra na fila e o bot troca sozinho quando a trava acabar.
        wait = conn.combat_lock_ms()
        if wait > 0:
            conn.queue_hunt(body.slug, source="manual")
            return {"ok": True, "confirmed": False, "queued": True, "waitMs": wait, "slug": body.slug}
        conn.queue_hunt(None)  # um pedido novo sem trava substitui qualquer fila antiga
        if conn.control is not None:
            conn.control.manual()     # escolher na mão vale mais que "Nenhum", pausa e Prey
        conn.pending_center = conn.center_hold = False
        before = conn.hunt.session
        await conn.hunt.select_hunt(body.slug)
        # O envio não prova nada: quem confirma é o evento `hunt` do jogo (recusa em combate/nível não responde).
        for _ in range(int(HUNT_CONFIRM_TIMEOUT_S / 0.25)):
            await asyncio.sleep(0.25)
            s = conn.hunt.session
            if (s is not before and s is not None and s.slug == body.slug) or conn.hunt.hunting(body.slug):
                return {"ok": True, "confirmed": True, "slug": body.slug}
        return {"ok": True, "confirmed": False, "slug": body.slug}

    @app.post("/api/accounts/{acc_id}/outland-tier")
    async def select_outland_tier(acc_id: int, body: OutlandTierIn, request: Request,
                                  tok: str | None = Query(None, alias="token")):
        """Troca o nível de Outland da conta (como o seletor do mapa do jogo)."""
        if (r := guard(request, tok)):
            return r
        conn = conn_of(acc_id)
        if conn is None:
            return JSONResponse({"error": "conta não encontrada ou desligada"}, status_code=404)
        if not conn.can_send:
            return JSONResponse({"error": "A conta está offline."}, status_code=409)
        tier = next((t for t in conn.outland_tiers if t["tier"] == body.tier), None)
        if tier is None:
            return JSONResponse({"error": "Nível de Outland desconhecido."}, status_code=400)
        level = conn.estado.get("level") or 0
        if level < tier["nivel"]:
            return JSONResponse({"error": f"{tier['rotulo']} pede nível {tier['nivel']} de treinador."}, status_code=400)
        await conn.hunt.select_outland_tier(tier["tier"])
        for _ in range(int(HUNT_CONFIRM_TIMEOUT_S / 0.25)):      # quem confirma é o `estado.outlandTier` do jogo
            await asyncio.sleep(0.25)
            if conn.outland_tier()["tier"] == tier["tier"] and conn.estado.get("outlandTier") == tier["tier"]:
                return {"ok": True, "confirmed": True, "tier": tier["tier"]}
        return {"ok": True, "confirmed": False, "tier": tier["tier"]}

    @app.post("/api/accounts/{acc_id}/pass/claim")
    async def claim_pass(acc_id: int, request: Request, tok: str | None = Query(None, alias="token")):
        """Resgata o dia do Passe de Batalha da conta (o mesmo botão do jogo)."""
        if (r := guard(request, tok)):
            return r
        conn = conn_of(acc_id)
        if conn is None:
            return JSONResponse({"error": "conta não encontrada ou desligada"}, status_code=404)
        if not conn.can_send:
            return JSONResponse({"error": "A conta está offline."}, status_code=409)
        why = conn.pass_status()
        if why == "nivel":
            return JSONResponse({"error": "O Passe de Batalha libera no nível 10 de treinador."}, status_code=400)
        if why == "ja_resgatado":
            return JSONResponse({"error": "O dia de hoje já foi resgatado. O próximo libera à meia-noite de Brasília."},
                                status_code=409)
        seq = conn.pass_claim_seq
        await conn.claim_pass()
        for _ in range(int(PASS_CLAIM_TIMEOUT_S / 0.25)):       # quem confirma é a resposta `passe.resgate` do jogo
            await asyncio.sleep(0.25)
            if conn.pass_claim_seq != seq:
                return {"ok": True, "confirmed": True, "claim": conn.pass_claim}
        return {"ok": True, "confirmed": False, "claim": None}

    @app.delete("/api/accounts/{acc_id}/hunt/queue")
    async def cancel_hunt_queue(acc_id: int, request: Request, tok: str | None = Query(None, alias="token")):
        if (r := guard(request, tok)):
            return r
        conn = conn_of(acc_id)
        if conn is None:
            return JSONResponse({"error": "conta não encontrada ou desligada"}, status_code=404)
        conn.queue_hunt(None)
        return {"ok": True}

    @app.get("/api/accounts/{acc_id}/sheet")
    async def pokemon_sheet(acc_id: int, request: Request, tok: str | None = Query(None, alias="token")):
        """Ficha do Pokémon equipado (o que a calculadora de hunt precisa), direto do estado do jogo."""
        if (r := guard(request, tok)):
            return r
        conn = conn_of(acc_id)
        if conn is None:
            return JSONResponse({"error": "conta não encontrada ou desligada"}, status_code=404)
        pk = conn.hunt.active_pokemon()
        if not pk or not isinstance(pk.get("stats"), dict) or not isinstance(pk.get("ivs"), dict):
            return JSONResponse({"error": "A conta não tem um Pokémon equipado com ficha completa."}, status_code=409)
        return {
            "id": pk.get("id"), "speciesId": pk.get("speciesId"), "nome": pk.get("nome"), "looktype": pk.get("looktype"),
            "level": pk.get("level") or 1, "shiny": bool(pk.get("shiny")), "quality": pk.get("quality"),
            "potencia": pk.get("potencia") or 1, "stats": pk["stats"], "ivs": pk["ivs"], "tmAoe": bool(pk.get("tmAoe")),
            "trainerLevel": conn.estado.get("level") or 1,
        }

    @app.post("/api/session/reset")
    async def reset_session(request: Request, tok: str | None = Query(None, alias="token"), account: int | None = None):
        """Zera a sessão (tempo e itens coletados) de uma conta ou de todas as ligadas."""
        if (r := guard(request, tok)):
            return r
        targets = [c for c in manager.connections() if account in (None, c.acc.index)]
        if not targets:
            return JSONResponse({"error": "conta não encontrada ou desligada"}, status_code=404)
        for c in targets:
            c.reset_session()
        return {"ok": True, "reset": [f"acc{c.acc.index}" for c in targets]}

    @app.post("/api/accounts/{acc_id}/automation")
    async def set_automation(acc_id: int, body: AutomationIn, request: Request,
                             tok: str | None = Query(None, alias="token")):
        """Poção por HP e Revive ao desmaiar: só altera as opções enviadas, o resto fica como o jogo mandou."""
        if (r := guard(request, tok)):
            return r
        conn = conn_of(acc_id)
        if conn is None:
            return JSONResponse({"error": "conta não encontrada ou desligada"}, status_code=404)
        patch = body.model_dump(exclude_none=True)
        if not patch:
            return JSONResponse({"error": "Nenhuma opção enviada."}, status_code=400)
        if not conn.can_send:
            return JSONResponse({"error": "A conta está offline."}, status_code=409)
        # No jogo os dois modos de bola são exclusivos: ligar um desliga o outro.
        if patch.get("autoBallAteCapturar"):
            patch["autoBallSemParar"] = False
        elif patch.get("autoBallSemParar"):
            patch["autoBallAteCapturar"] = False
        await conn.set_automation(patch)
        return {"ok": True, "sent": sorted(patch)}

    @app.post("/api/accounts/{acc_id}/auto-sell")
    async def auto_sell(acc_id: int, body: AutoSellIn, request: Request,
                        tok: str | None = Query(None, alias="token")):
        """Venda automática do jogo (shop.autoVendaDepot): vende capturas comuns por coins."""
        if (r := guard(request, tok)):
            return r
        conn = conn_of(acc_id)
        if conn is None:
            return JSONResponse({"error": "conta não encontrada ou desligada"}, status_code=404)
        if not conn.can_send:
            return JSONResponse({"error": "A conta está offline."}, status_code=409)
        await conn.hunt._ws.send(json.dumps({"t": "shop.autoVendaDepot", "ativo": body.on}))
        return {"ok": True}

    @app.post("/api/accounts/{acc_id}/center")
    async def go_center(acc_id: int, request: Request, tok: str | None = Query(None, alias="token")):
        """Voltar ao Center (centro.ir). Durante o combate o jogo recusa: avisa em vez de enviar."""
        if (r := guard(request, tok)):
            return r
        conn = conn_of(acc_id)
        if conn is None:
            return JSONResponse({"error": "conta não encontrada ou desligada"}, status_code=404)
        if not conn.can_send:
            return JSONResponse({"error": "A conta está offline."}, status_code=409)
        wait = conn.combat_lock_ms()
        if wait > 0:
            return JSONResponse({"error": f"Em combate: aguarde {wait // 1000 + 1}s para voltar ao Center."}, status_code=409)
        if conn.tower_busy:
            return JSONResponse({"error": "Pokémon na Torre: espere a Torre acabar para ir ao Center."}, status_code=409)
        conn.center_hold = True
        await conn.hunt.go_to_center()
        conn.on_center_click()           # a automação espera 2 min (padrão) para a pessoa mexer na conta com calma
        return {"ok": True}

    @app.post("/api/accounts/{acc_id}/equip")
    async def equip(acc_id: int, body: EquipIn, request: Request, tok: str | None = Query(None, alias="token")):
        if (r := guard(request, tok)):
            return r
        conn = conn_of(acc_id)
        if conn is None:
            return JSONResponse({"error": "conta não encontrada ou desligada"}, status_code=404)
        if not conn.can_send:
            return JSONResponse({"error": "A conta está offline."}, status_code=409)
        is_ball = body.kind == "ball"
        if (is_ball and body.id not in BALL_NAMES) or (not is_ball and body.id not in KNOWN_POTION_IDS):
            return JSONResponse({"error": "Item inválido."}, status_code=400)
        await conn.set_automation({"ballIds": [body.id]} if is_ball else {"potionIds": [body.id]})
        # A escolha vira o alvo da reposição automática (e sobrevive a reinícios).
        field = "ball_id" if is_ball else "potion_id"
        store.update_account(acc_id, {"options": {field: body.id}})
        conn.acc = replace(conn.acc, **{field: body.id})
        bucket = "balls" if is_ball else "items"
        stock = int((conn.estado.get(bucket) or {}).get(str(body.id), 0) or 0)
        threshold = conn.acc.ball_restock_threshold if is_ball else conn.acc.potion_restock_threshold
        enabled = conn.acc.auto_ball_restock if is_ball else conn.acc.auto_potion
        buyable = (body.id in BUYABLE_BALL_IDS) if is_ball else True
        will_buy = enabled and buyable and stock < threshold
        if will_buy:
            await conn.restock_now("ball" if is_ball else "item")
        return {"ok": True, "stock": stock, "willBuy": will_buy, "restockEnabled": enabled, "buyable": buyable}
