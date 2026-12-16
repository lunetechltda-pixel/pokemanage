"""Perfis de automação: um conjunto de configurações com nome, para aplicar em qualquer conta.

Nasce no editor da tela (ver profile_form.py) ou copiado de uma conta.

Um perfil guarda (tudo opcional, o que não existir na conta não entra):
  hunt            hunt a iniciar ao aplicar
  automation      opções do próprio jogo (poção por HP, Revive, modos de bola, voltar à hunt, poção/bola/Revive escolhidos)
  autoSell        venda automática do jogo
  options         compras automáticas e escolhas do bot (mínimo, máximo, poção/bola)
  route           rota de evolução (ligada + degraus)
  antiwipeMode    modo da proteção anti-wipe (o Pokémon Foco é de cada conta e não vai no perfil)
  huntMode        modo automático de hunt (XP ou Gemas/Outland). Ligado, ele manda na hunt: a hunt fixa e a rota não valem
  towerRaid       Torre diária e Raid semanal (horário, andar-alvo, plano B de tokens)
  marketSell      regras de venda no Market
  autoEvolve      auto-evolução (incluindo comprar a pedra)
  captureFilter   filtro de espécies da captura

Aplicar: mudanças em `options` reiniciam a conta (o bot só lê isso ao conectar), então o resto é enviado
quando ela volta online. Sem mudança em `options`, tudo é enviado na hora.
"""
from __future__ import annotations

import asyncio
from tasks import spawn
import json
import logging
from typing import TYPE_CHECKING

import config
from anti_wipe import team_of
from hunt_control import HuntControl
from hunt_mode import MODES as HUNT_MODES

if TYPE_CHECKING:
    from connection import AccountConnection
    from manager import AccountManager
    from store import Store

log = logging.getLogger("profiles")

MAX_PROFILES = 20
GAME_KEYS = ("autoPotion", "hpLimiar", "autoRevive", "autoBallAteCapturar", "autoBallSemParar",
             "autoVoltarHunt", "reviveIds", "potionIds", "ballIds")
OPTION_KEYS = ("auto_catch", "auto_potion", "potion_id", "potion_restock_threshold", "potion_restock_qty",
               "potion_restock_max", "auto_ball_restock", "ball_id", "ball_restock_threshold",
               "ball_restock_qty", "ball_restock_max", "auto_revive_restock", "revive_restock_threshold",
               "revive_restock_max")
# seção do perfil -> prefixo da chave em `settings` (o conteúdo é o JSON que cada automação já salva)
SECTIONS = {"huntMode": "huntmode", "towerRaid": "towerraid", "marketSell": "marketsell",
            "autoEvolve": "autoevo", "captureFilter": "capfilter"}


class ProfileError(Exception):
    def __init__(self, message: str, status: int = 400) -> None:
        super().__init__(message)
        self.status = status


# ------------------------------------------------------------------ armazenamento
def load(store: "Store") -> list[dict]:
    try:
        raw = json.loads(store.get_setting("profiles_json") or "[]")
    except ValueError:
        return []
    return [p for p in raw if isinstance(p, dict) and "id" in p]


def _save(store: "Store", profiles: list[dict]) -> None:
    store.set_setting("profiles_json", json.dumps(profiles, ensure_ascii=False))


def find(store: "Store", profile_id: int) -> dict | None:
    return next((p for p in load(store) if p["id"] == profile_id), None)


def _clean_name(name: str, profiles: list[dict], ignore_id: int | None = None) -> str:
    n = (name or "").strip()
    if not n:
        raise ProfileError("Dê um nome ao perfil.")
    if len(n) > 40:
        raise ProfileError("O nome pode ter até 40 caracteres.")
    if any(p["name"].lower() == n.lower() and p["id"] != ignore_id for p in profiles):
        raise ProfileError("Já existe um perfil com esse nome.", 409)
    return n


def add(store: "Store", name: str, data: dict) -> dict:
    profiles = load(store)
    if len(profiles) >= MAX_PROFILES:
        raise ProfileError(f"Limite de {MAX_PROFILES} perfis atingido. Apague um para criar outro.", 409)
    n = _clean_name(name, profiles)
    p = {"id": max((x["id"] for x in profiles), default=0) + 1, "name": n, "data": data}
    _save(store, [*profiles, p])
    return p


def rename(store: "Store", profile_id: int, name: str) -> bool:
    profiles = load(store)
    p = next((x for x in profiles if x["id"] == profile_id), None)
    if p is None:
        return False
    p["name"] = _clean_name(name, profiles, ignore_id=profile_id)
    _save(store, profiles)
    return True


def update(store: "Store", profile_id: int, name: str, data: dict) -> dict | None:
    """Salva o que veio do editor, sem perder o que o editor não mostra (Torre, auto-evolução, rota)."""
    profiles = load(store)
    p = next((x for x in profiles if x["id"] == profile_id), None)
    if p is None:
        return None
    p["name"] = _clean_name(name, profiles, ignore_id=profile_id)
    old = p["data"]
    automation = {k: v for k, v in (old.get("automation") or {}).items() if k not in ("potionIds", "ballIds")}
    merged = {**old, **data,
              "automation": {**automation, **data["automation"]},
              "options": {**(old.get("options") or {}), **data["options"]}}
    merged.pop("marketSell", None)      # a venda agora fica nos perfis de venda
    if _hunt_mode_on(merged):
        merged.pop("hunt", None)
        merged.pop("route", None)
    p["data"] = merged
    _save(store, profiles)
    return p


def delete(store: "Store", profile_id: int) -> bool:
    profiles = load(store)
    if not any(p["id"] == profile_id for p in profiles):
        return False
    _save(store, [p for p in profiles if p["id"] != profile_id])
    for row in store.list_accounts():
        if store.get_setting(f"profile_active:{row['id']}") == str(profile_id):
            store.set_setting(f"profile_active:{row['id']}", "")
    return True


def off_accounts(store: "Store") -> list[str]:
    """Contas com o Perfil de Hunt em "Nenhum"."""
    return [f"acc{row['id']}" for row in store.list_accounts() if store.get_flag(f"hunt_off:{row['id']}")]


async def disable(manager: "AccountManager", store: "Store", acc_id: int) -> dict:
    """Perfil de Hunt "Nenhum": a conta para de caçar e de comprar consumíveis, na hora."""
    if store.get_account(acc_id) is None:
        raise ProfileError("conta não encontrada", 404)
    store.set_flag(f"hunt_off:{acc_id}", True)
    store.set_setting(f"profile_active:{acc_id}", "")
    store.set_flag(f"route_enabled:{acc_id}", False)
    store.set_flag(f"return_to_hunt:{acc_id}", False)
    store.set_setting(f"antiwipe_mode:{acc_id}", "off")
    mode = _section(store, f"huntmode:{acc_id}")
    if mode:
        store.set_setting(f"huntmode:{acc_id}", json.dumps({**mode, "mode": "off"}, ensure_ascii=False))
    prey = _section(store, f"prey:{acc_id}")
    if prey.get("on"):
        store.set_setting(f"prey:{acc_id}", json.dumps({**prey, "on": False}))

    conn = manager.get(acc_id)
    warnings: list[str] = []
    if conn is None:
        return {"ok": True, "restart": False, "warnings": warnings}
    conn.control = conn.control or HuntControl(conn, store)
    conn.control.set_off(True)
    if conn.control.prey_on:
        conn.control.set_prey({**conn.control.prey, "on": False})
    conn.request_center()
    if conn.can_send and (conn.estado.get("automation") or {}).get("autoVoltarHunt"):
        await conn.set_automation({"autoVoltarHunt": False})     # senão o próprio jogo devolve a conta à hunt
    return {"ok": True, "restart": False, "warnings": warnings}


def active_map(store: "Store") -> dict[str, int]:
    ids = {p["id"] for p in load(store)}
    out: dict[str, int] = {}
    for row in store.list_accounts():
        raw = store.get_setting(f"profile_active:{row['id']}")
        if raw.isdigit() and int(raw) in ids:
            out[f"acc{row['id']}"] = int(raw)
    return out


# ------------------------------------------------------------------ capturar
def _section(store: "Store", key: str) -> dict:
    try:
        raw = json.loads(store.get_setting(key) or "{}")
    except ValueError:
        return {}
    return raw if isinstance(raw, dict) else {}


def _hunt_mode_on(data: dict) -> bool:
    mode = (data.get("huntMode") or {}).get("mode")
    return mode in HUNT_MODES and mode != "off"


def capture(conn: "AccountConnection", store: "Store") -> dict:
    est = conn.estado
    auto = est.get("automation") or {}
    acc_id = conn.acc.index
    hunt = None if est.get("noCentro") else est.get("huntSlug")
    return {
        "hunt": hunt or None,
        "automation": {k: auto[k] for k in GAME_KEYS if k in auto},
        "autoSell": auto.get("autoVendaDepot") is True,
        "options": {k: getattr(conn.acc, k) for k in OPTION_KEYS},
        "route": {"enabled": store.get_flag(f"route_enabled:{acc_id}"),
                  "steps": [{"level": s["level"], "slug": s["slug"]} for s in store.list_route(acc_id)]},
        "antiwipeMode": store.get_setting(f"antiwipe_mode:{acc_id}").strip() or "off",
        "returnToHunt": store.get_flag(f"return_to_hunt:{acc_id}"),
        **{name: _section(store, f"{prefix}:{acc_id}") for name, prefix in SECTIONS.items()},
    }


def summary(data: dict) -> str:
    """Resumo curto para a lista: o que o perfil liga."""
    parts: list[str] = []
    if _hunt_mode_on(data):
        hunt = data["huntMode"]
        bestiary = f"Bestiário {hunt.get('bestiaryMin') or 25000:,}–{hunt.get('bestiaryMax') or 30000:,}".replace(",", ".")
        parts.append({"xp": "modo XP", "gold": "modo Ouro", "kills": "modo mais abates/min", "outland": "modo Gemas", "pokedex": "completar Pokédex",
                      "bestiary": bestiary,
                      "species": f"procura {hunt.get('species')}", "drop": f"drop {hunt.get('drop')}"}[hunt["mode"]])
    elif data.get("hunt"):
        parts.append(f"hunt {data['hunt']}")
    a = data.get("automation") or {}
    if a.get("autoPotion"):
        parts.append(f"poção até {round((a.get('hpLimiar') or 0.4) * 100)}% HP")
    if a.get("autoRevive"):
        parts.append("Revive")
    if a.get("autoBallAteCapturar"):
        parts.append("bola até capturar")
    if a.get("autoBallSemParar"):
        parts.append("bola sem parar")
    if data.get("autoSell"):
        parts.append("venda automática")
    if (data.get("route") or {}).get("enabled") and not _hunt_mode_on(data):
        parts.append(f"rota ({len(data['route']['steps'])})")
    if data.get("antiwipeMode") not in (None, "off"):
        parts.append(f"anti-wipe {data['antiwipeMode']}")
    tower = data.get("towerRaid") or {}
    if tower.get("tower"):
        parts.append(f"Torre {tower.get('target') or 10} às {tower.get('hour', 18):02d}:{tower.get('minute', 0):02d}")
    if tower.get("raid"):
        parts.append("Raid")
    sell = data.get("marketSell") or {}
    if sell.get("on") and sell.get("rules"):
        parts.append(f"Market ({len(sell['rules'])})")
    if (data.get("autoEvolve") or {}).get("on"):
        parts.append("auto-evolução")
    return " · ".join(parts) or "sem automações ligadas"


# ------------------------------------------------------------------ aplicar
def options_diff(current: dict, wanted: dict) -> dict:
    """Só as opções que mudam (comparando com o que a conta tem hoje, padrões incluídos)."""
    base = {**config.OPTION_DEFAULTS, **current}
    return {k: v for k, v in wanted.items() if k in OPTION_KEYS and base.get(k) != v}


async def _send_live(conn: "AccountConnection", data: dict, warnings: list[str]) -> None:
    if data.get("automation"):
        await conn.set_automation(dict(data["automation"]))
    if "autoSell" in data and (conn.estado.get("automation") or {}).get("autoVendaDepot") is not data["autoSell"]:
        await conn.hunt._ws.send(json.dumps({"t": "shop.autoVendaDepot", "ativo": bool(data["autoSell"])}))
    slug = None if _hunt_mode_on(data) else data.get("hunt")
    if slug:
        if any(isinstance(h, dict) and h.get("slug") == slug for h in conn.hunts):
            if conn.estado.get("noCentro") or conn.estado.get("huntSlug") != slug:
                if not conn.queue_hunt(slug) and conn.control is not None:
                    warnings.append(f"A hunt do perfil fica para depois: {conn.control.blocker('auto')}")
        else:
            warnings.append(f"A hunt {slug} não existe nesta conta: ficou como estava.")


def is_vip(estado: dict) -> bool:
    return ((estado.get("loja") or {}).get("vipAte") or 0) > (estado.get("servidorAgora") or 0)


NO_VIP_NOTE = "Esta conta não tem VIP, e os modos de bola do jogo são só do VIP: ela joga a bola ao matar."


def _for_account(conn: "AccountConnection", data: dict, warnings: list[str]) -> dict:
    """Quem joga a bola: o jogo (até capturar / sem parar, só com VIP) ou o bot (uma por Pokémon derrotado).
    A conta nunca fica sem jogar: sem VIP o pedido do jogo vira bola do bot. A captura é sempre de tudo (perfis
    antigos com "não capturar" ou lista de espécies viram o padrão)."""
    auto = data.get("automation") or {}
    native = bool(auto.get("autoBallAteCapturar") or auto.get("autoBallSemParar"))
    out = {**data, "captureFilter": {"mode": "all", "species": []}}
    if native and is_vip(conn.estado):
        out["options"] = {**(data.get("options") or {}), "auto_catch": False}
        return out
    out["options"] = {**(data.get("options") or {}), "auto_catch": True}
    if native:
        warnings.append(NO_VIP_NOTE)
        out["automation"] = {**auto, "autoBallAteCapturar": False, "autoBallSemParar": False}
    return out


async def apply(manager: "AccountManager", store: "Store", acc_id: int, profile: dict,
                *, wait_s: float = 90.0) -> dict:
    conn = manager.get(acc_id)
    if conn is None:
        raise ProfileError("conta não encontrada ou desligada", 404)
    if not conn.can_send:
        raise ProfileError("A conta está offline.", 409)
    warnings: list[str] = []
    data = _for_account(conn, profile["data"], warnings)

    # Escolher um perfil sai do "Nenhum".
    store.set_flag(f"hunt_off:{acc_id}", False)
    if conn.control is not None:
        conn.control.set_off(False)
    conn.pending_center = False

    # Peças guardadas no banco: valem na hora.
    protect = data.get("antiwipeMode") or "off"
    store.set_setting(f"antiwipe_mode:{acc_id}", protect)
    if protect != "off" and not store.get_setting(f"focus_id:{acc_id}").strip():
        team = team_of(conn.estado)
        # sem Pokémon principal a proteção não age: fica o líder que a conta está usando (não o primeiro slot,
        # que pode ser outro). Isto só protege contra wipe: NÃO decide quem fica em campo (ver lead_guard).
        lead = next((p for p in team if p.get("id") == conn.estado.get("activeId")), None) or (team[0] if team else None)
        if lead is not None:
            store.set_setting(f"focus_id:{acc_id}", str(lead.get("id")))
            warnings.append(f"Pokémon protegido contra wipe: {lead.get('nome')}. Troque em Automações se quiser outro.")
    if "returnToHunt" in data:
        store.set_flag(f"return_to_hunt:{acc_id}", bool(data["returnToHunt"]))
    for name, prefix in SECTIONS.items():
        if name == "marketSell":
            continue                           # a venda mora nos perfis de venda (ou nas regras da conta): perfil de Hunt
                                               # antigo ainda trazia `marketSell` e apagava a reserva a cada "Aplicar"
        if name == "towerRaid" and store.get_setting(f"activityprofile_active:{acc_id}"):
            continue                           # idem para o perfil de atividades
        if name in data:                       # perfil antigo não tem a seção: a conta fica como está
            store.set_setting(f"{prefix}:{acc_id}", json.dumps(data[name], ensure_ascii=False))
    if "captureFilter" in data:
        store.set_setting(f"capcaught:{acc_id}", "")
    route = data.get("route")
    if route is None and _hunt_mode_on(data):
        store.set_flag(f"route_enabled:{acc_id}", False)
    if route is not None:
        known = {h.get("slug") for h in conn.hunts if isinstance(h, dict)}
        steps = [s for s in route.get("steps", []) if s["slug"] in known]
        for s in route.get("steps", []):
            if s["slug"] not in known:
                warnings.append(f"Degrau da rota ignorado: a hunt {s['slug']} não existe nesta conta.")
        store.set_route(acc_id, steps)
        store.set_flag(f"route_enabled:{acc_id}",
                       bool(route.get("enabled")) and bool(steps) and not _hunt_mode_on(data))
        if conn.route is not None:
            conn.route.reset()
    store.set_setting(f"profile_active:{acc_id}", str(profile["id"]))

    changed = options_diff(store.get_account(acc_id)["options"], data.get("options") or {})
    if not changed:
        await _send_live(conn, data, warnings)
        return {"ok": True, "restart": False, "warnings": warnings}

    await manager.update(acc_id, {"options": changed})

    async def _after_restart() -> None:
        waited = 0.0
        while waited < wait_s:
            new = manager.get(acc_id)
            if new is not None and new is not conn and new.can_send:
                try:
                    await _send_live(new, data, [])
                except Exception:  # noqa: BLE001
                    log.exception("[acc%s] falha ao enviar o perfil depois do reinício", acc_id)
                return
            await asyncio.sleep(0.5)
            waited += 0.5
        log.warning("[acc%s] a conta não voltou a tempo: o perfil ficou só nas opções salvas", acc_id)

    spawn(_after_restart(), f"apply-profile:acc{acc_id}")
    return {"ok": True, "restart": True, "warnings": warnings}
