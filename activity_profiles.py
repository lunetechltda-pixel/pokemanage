"""Perfis de Atividades: Torre diária, Raid semanal, Boss, Passe de Batalha e PvP num conjunto com nome.

Cada conta usa um perfil (ou nenhum). Escolher o perfil grava a configuração na conta; "nenhum" desliga as
atividades. Editar o perfil atualiza as contas que o usam. O horário da Torre pode ser trocado por conta
(`towertime:{n}`) sem criar um perfil para cada uma.

Guardado em `settings`: `activityprofiles_json`, `activityprofile_active:{n}`. O que cada conta executa fica
onde já ficava: `towerraid:{n}` (Torre e Raid), as opções `pvp_auto`/`boss_revive` da conta, e `activities:{n}`
(Passe e Boss, lidos pelo activities.py).
"""
from __future__ import annotations

import copy
import json
from dataclasses import replace
from typing import TYPE_CHECKING, Callable

import top_catch as tc
import tower_boss
from tower_raid import DEFAULT_CHOICES, FLOOR_KINDS, JITTER_MAX_S, OPTION_ID, SHORTAGE, TARGETS

if TYPE_CHECKING:
    from connection import AccountConnection
    from store import Store

MAX_PROFILES = 20
MAX_FIGHTS = 20
DEFAULT_DATA: dict = {
    "tower": {"on": False, "target": 10, "hour": 18, "minute": 0, "jitter": JITTER_MAX_S // 60,
              "onShortage": "skip", "maxTokenPrice": 0, "choices": DEFAULT_CHOICES, "smart": False,
              "boss": tower_boss.DEFAULT_BOSS},
    "topCatch": dict(tc.DEFAULTS),
    "raid": {"on": False, "keepToken": True},
    "boss": {"on": False, "key": "", "perDay": 1, "keepTokens": 0, "buyRevive": False},
    "pass": {"on": False},
    "pvp": {"on": False},
}


class ActivityError(Exception):
    def __init__(self, message: str, status: int = 400) -> None:
        super().__init__(message)
        self.status = status


def default_data() -> dict:
    return copy.deepcopy(DEFAULT_DATA)


def _int(value, what: str, low: int, high: int) -> int:
    try:
        n = int(value)
    except (TypeError, ValueError):
        raise ActivityError(f"{what}: digite um número.") from None
    if not low <= n <= high:
        raise ActivityError(f"{what}: use um valor de {low} a {high}.")
    return n


def _choices(raw) -> dict:
    """As opções da Torre marcadas por tipo de andar (lista vazia = não escolher nada nesse tipo)."""
    if not isinstance(raw, dict):
        return {k: list(v) for k, v in DEFAULT_CHOICES.items()}
    out = {}
    for kind in FLOOR_KINDS:
        ids = raw.get(kind, DEFAULT_CHOICES[kind])
        if not isinstance(ids, list) or any(not isinstance(i, str) or not OPTION_ID.match(i) for i in ids):
            raise ActivityError("Escolhas da Torre: marque só opções da lista.")
        out[kind] = list(dict.fromkeys(ids))
    return out


def clean(data: dict) -> dict:
    """Completa o que faltar e valida. ActivityError com a explicação quando algo não serve."""
    out = default_data()
    for key, part in out.items():
        raw = (data or {}).get(key)
        if isinstance(raw, dict):
            part.update({k: v for k, v in raw.items() if k in part})
        part["on"] = bool(part["on"])
    tower, raid, boss = out["tower"], out["raid"], out["boss"]
    try:
        out["topCatch"] = tc.clean(out["topCatch"])
    except ValueError as e:
        raise ActivityError(str(e)) from None
    if (text := tc.conflict(out["topCatch"], {"tower": bool(tower["on"]), "hour": tower["hour"], "minute": tower["minute"],
                                              "jitter": tower["jitter"], "target": tower["target"]})):
        raise ActivityError(text)
    tower["target"] = _int(tower["target"], "Andar da Torre", 10, 100)
    if tower["target"] not in TARGETS:
        raise ActivityError("O andar-alvo da Torre deve ser 10, 20, 30, 40, 50, 60 ou 100.")
    tower["hour"] = _int(tower["hour"], "Hora da Torre", 0, 23)
    tower["minute"] = _int(tower["minute"], "Minuto da Torre", 0, 59)
    tower["jitter"] = _int(tower["jitter"], "Atraso aleatório", 0, JITTER_MAX_S // 60)
    if tower["onShortage"] not in SHORTAGE:
        raise ActivityError("Escolha o que fazer quando faltar Boss Token.")
    tower["maxTokenPrice"] = _int(tower["maxTokenPrice"], "Preço máximo do token", 0, 10**12)
    tower["choices"] = _choices(tower["choices"])
    tower["smart"] = bool(tower["smart"])
    try:
        tower["boss"] = tower_boss.clean(tower["boss"])
    except ValueError as e:
        raise ActivityError(str(e)) from None
    if tower["on"] and tower["onShortage"] == "buy" and tower["maxTokenPrice"] < 1:
        raise ActivityError("Para comprar token, defina o preço máximo em ouro por token.")
    raid["keepToken"] = bool(raid["keepToken"])
    boss["key"] = str(boss["key"] or "").strip()
    boss["perDay"] = _int(boss["perDay"], "Lutas de boss por dia", 1, MAX_FIGHTS)
    boss["keepTokens"] = _int(boss["keepTokens"], "Boss Tokens guardados", 0, 100_000)
    boss["buyRevive"] = bool(boss["buyRevive"])
    if boss["on"] and not boss["key"]:
        raise ActivityError("Escolha qual boss a conta deve enfrentar.")
    return out


def summary(data: dict) -> str:
    d = {**default_data(), **(data or {})}
    tower, boss = d["tower"], d["boss"]
    parts = []
    if tower["on"]:
        parts.append(f"Torre até o {tower['target']} às {tower['hour']:02d}:{tower['minute']:02d}")
    if d["topCatch"]["on"]:
        top = d["topCatch"]
        parts.append("Top Catch sempre" if top.get("scheduleMode") == "always" else f"Top Catch {top['start']}–{top['end']}")
    if d["raid"]["on"]:
        parts.append("Raid semanal")
    if boss["on"]:
        parts.append(f"Boss {boss['perDay']}× por dia")
    if d["pass"]["on"]:
        parts.append("resgata o Passe")
    if d["pvp"]["on"]:
        parts.append("PvP")
    return " · ".join(parts) or "nada ligado"


# ------------------------------------------------------------------ armazenamento
def load(store: "Store") -> list[dict]:
    try:
        raw = json.loads(store.get_setting("activityprofiles_json") or "[]")
    except ValueError:
        return []
    return [p for p in raw if isinstance(p, dict) and "id" in p]


def _save(store: "Store", profiles: list[dict]) -> None:
    store.set_setting("activityprofiles_json", json.dumps(profiles, ensure_ascii=False))


def _name(name: str, profiles: list[dict], ignore_id: int | None = None) -> str:
    n = (name or "").strip()
    if not n:
        raise ActivityError("Dê um nome ao perfil de atividades.")
    if len(n) > 40:
        raise ActivityError("O nome pode ter até 40 caracteres.")
    if any(p["name"].lower() == n.lower() and p["id"] != ignore_id for p in profiles):
        raise ActivityError("Já existe um perfil de atividades com esse nome.", 409)
    return n


def _find(profiles: list[dict], profile_id: int) -> dict:
    p = next((x for x in profiles if x["id"] == profile_id), None)
    if p is None:
        raise ActivityError("perfil de atividades não encontrado", 404)
    return p


def _users(store: "Store", profile_id: int) -> list[int]:
    return [row["id"] for row in store.list_accounts()
            if store.get_setting(f"activityprofile_active:{row['id']}") == str(profile_id)]


def active_map(store: "Store") -> dict[str, int]:
    ids = {p["id"] for p in load(store)}
    out: dict[str, int] = {}
    for row in store.list_accounts():
        raw = store.get_setting(f"activityprofile_active:{row['id']}")
        if raw.isdigit() and int(raw) in ids:
            out[f"acc{row['id']}"] = int(raw)
    return out


def _json(store: "Store", key: str) -> dict:
    try:
        raw = json.loads(store.get_setting(key) or "{}")
    except ValueError:
        return {}
    return raw if isinstance(raw, dict) else {}


def custom_accounts(store: "Store") -> list[str]:
    """Contas com atividades ligadas que não vieram de um perfil (configuradas antes dos perfis)."""
    active = active_map(store)
    out = []
    for row in store.list_accounts():
        tower = _json(store, f"towerraid:{row['id']}")
        if f"acc{row['id']}" not in active and (tower.get("tower") or tower.get("raid") or row["options"].get("pvp_auto")):
            out.append(f"acc{row['id']}")
    return out


def times(store: "Store") -> dict[str, dict]:
    """Horários da Torre trocados por conta."""
    out = {}
    for row in store.list_accounts():
        t = _json(store, f"towertime:{row['id']}")
        if t:
            out[f"acc{row['id']}"] = t
    return out


# ------------------------------------------------------------------ gravar na conta
def _write(store: "Store", acc_id: int, data: dict, conn: "AccountConnection | None") -> None:
    tower, raid, boss = data["tower"], data["raid"], data["boss"]
    own = _json(store, f"towertime:{acc_id}")
    saved = _json(store, f"towerraid:{acc_id}")
    before = _json(store, f"activities:{acc_id}")
    # O que foi ajustado na aba Torre da conta (andar máximo, lados e blocos do chefe) manda sobre o perfil.
    kept = {k: saved[k] for k in ("custom", "target", "choices", "boss", "strategy", "floors", "bossBlocks")
            if k in saved} if saved.get("custom") else {}
    store.set_setting(f"towerraid:{acc_id}", json.dumps({
        "tower": tower["on"], "raid": raid["on"], "target": tower["target"],
        "hour": own.get("hour", tower["hour"]), "minute": own.get("minute", tower["minute"]),
        "jitter": tower["jitter"], "keepRaidToken": raid["keepToken"], "onShortage": tower["onShortage"],
        "maxTokenPrice": tower["maxTokenPrice"], "choices": tower["choices"],
        "smart": saved.get("smart", tower["smart"]),          # agora é um ajuste da aba Torre da conta
        "boss": tower["boss"], **kept}))
    store.set_setting(f"topcatch:{acc_id}", json.dumps(data["topCatch"], ensure_ascii=False))
    pvp, revive = data["pvp"]["on"], boss["on"] and boss["buyRevive"]
    store.set_setting(f"activities:{acc_id}", json.dumps(
        {"pass": data["pass"]["on"], "boss": {k: boss[k] for k in ("on", "key", "perDay", "keepTokens")},
         "pvp": pvp, "revive": revive}))
    # A fila de PvP e o auto-revive têm as próprias abas: o perfil liga o que pede e só desliga o que um perfil ligou.
    options = {}
    for option, key, wanted in (("pvp_auto", "pvp", pvp), ("boss_revive", "revive", revive)):
        if wanted or (before and before.get(key, True)):
            options[option] = wanted
    if not options:
        return
    store.update_account(acc_id, {"options": options})   # sem reiniciar
    if conn is not None:
        if "pvp_auto" in options:
            conn.pvp.auto = pvp
        if "boss_revive" in options:
            conn.boss.buy_revive = revive
        conn.acc = replace(conn.acc, **options)


def apply(store: "Store", acc_id: int, profile_id: int, conn: "AccountConnection | None" = None) -> None:
    """Põe a conta no perfil; `profile_id` 0 desliga as atividades."""
    if store.get_account(acc_id) is None:
        raise ActivityError("conta não encontrada", 404)
    if profile_id == 0:
        _write(store, acc_id, default_data(), conn)
        store.set_setting(f"activityprofile_active:{acc_id}", "")
        return
    p = _find(load(store), profile_id)
    _write(store, acc_id, clean(p["data"]), conn)
    store.set_setting(f"activityprofile_active:{acc_id}", str(profile_id))


def set_time(store: "Store", acc_id: int, hour: int | None, minute: int | None,
             conn: "AccountConnection | None" = None) -> None:
    """Horário da Torre só desta conta; None volta ao do perfil."""
    if store.get_account(acc_id) is None:
        raise ActivityError("conta não encontrada", 404)
    if hour is None:
        store.set_setting(f"towertime:{acc_id}", "")
    else:
        own = {"hour": _int(hour, "Hora da Torre", 0, 23), "minute": _int(minute or 0, "Minuto da Torre", 0, 59)}
        store.set_setting(f"towertime:{acc_id}", json.dumps(own))
    active = active_map(store).get(f"acc{acc_id}")
    if active:
        _write(store, acc_id, clean(_find(load(store), active)["data"]), conn)
    elif hour is not None:
        cfg = _json(store, f"towerraid:{acc_id}")
        store.set_setting(f"towerraid:{acc_id}", json.dumps({**cfg, "hour": int(hour), "minute": int(minute or 0)}))


def add(store: "Store", name: str, data: dict) -> dict:
    profiles = load(store)
    if len(profiles) >= MAX_PROFILES:
        raise ActivityError(f"Limite de {MAX_PROFILES} perfis de atividades atingido.", 409)
    p = {"id": max((x["id"] for x in profiles), default=0) + 1, "name": _name(name, profiles), "data": clean(data)}
    _save(store, [*profiles, p])
    return p


def update(store: "Store", profile_id: int, name: str, data: dict,
           conn_of: Callable[[int], "AccountConnection | None"] = lambda _id: None) -> dict:
    profiles = load(store)
    p = _find(profiles, profile_id)
    p["name"], p["data"] = _name(name, profiles, ignore_id=profile_id), clean(data)
    _save(store, profiles)
    for acc_id in _users(store, profile_id):
        _write(store, acc_id, p["data"], conn_of(acc_id))
    return p


def delete(store: "Store", profile_id: int,
           conn_of: Callable[[int], "AccountConnection | None"] = lambda _id: None) -> None:
    profiles = load(store)
    _find(profiles, profile_id)
    for acc_id in _users(store, profile_id):
        apply(store, acc_id, 0, conn_of(acc_id))
    _save(store, [p for p in profiles if p["id"] != profile_id])
