"""Perfis de venda: um conjunto de regras de venda no Market com nome, escolhido no Dashboard.

Cada conta usa um perfil (ou nenhum). Escolher o perfil grava as regras na conta e liga a venda;
"nenhum" desliga. Editar o perfil atualiza as contas que o usam (o bot relê as regras a cada ciclo,
então não precisa reiniciar nada). Guardado em `settings`: `saleprofiles_json` e `saleprofile_active:{n}`.
"""
from __future__ import annotations

import json
from typing import TYPE_CHECKING

from market_sell import normalize_rule

if TYPE_CHECKING:
    from store import Store

MAX_PROFILES = 20


class SaleError(Exception):
    def __init__(self, message: str, status: int = 400) -> None:
        super().__init__(message)
        self.status = status


def load(store: "Store") -> list[dict]:
    try:
        raw = json.loads(store.get_setting("saleprofiles_json") or "[]")
    except ValueError:
        return []
    return [p for p in raw if isinstance(p, dict) and "id" in p]


def _save(store: "Store", profiles: list[dict]) -> None:
    store.set_setting("saleprofiles_json", json.dumps(profiles, ensure_ascii=False))


def _clean(name: str, rules: list[dict], profiles: list[dict], ignore_id: int | None = None) -> tuple[str, list[dict]]:
    n = (name or "").strip()
    if not n:
        raise SaleError("Dê um nome ao perfil de venda.")
    if len(n) > 40:
        raise SaleError("O nome pode ter até 40 caracteres.")
    if any(p["name"].lower() == n.lower() and p["id"] != ignore_id for p in profiles):
        raise SaleError("Já existe um perfil de venda com esse nome.", 409)
    try:
        clean = [normalize_rule(r) for r in rules]
    except ValueError as e:
        raise SaleError(str(e)) from None
    if len({r["itemId"] for r in clean}) != len(clean):
        raise SaleError("Há itens repetidos no perfil.")
    return n, clean


def add(store: "Store", name: str, rules: list[dict]) -> dict:
    profiles = load(store)
    n, clean = _clean(name, rules, profiles)
    if len(profiles) >= MAX_PROFILES:
        raise SaleError(f"Limite de {MAX_PROFILES} perfis de venda atingido.", 409)
    p = {"id": max((x["id"] for x in profiles), default=0) + 1, "name": n, "rules": clean}
    _save(store, [*profiles, p])
    return p


def _users(store: "Store", profile_id: int) -> list[int]:
    return [row["id"] for row in store.list_accounts()
            if store.get_setting(f"saleprofile_active:{row['id']}") == str(profile_id)]


def enabled(profile: dict) -> bool:
    """A chave geral do perfil. Perfil salvo antes de ela existir está ligado."""
    return profile.get("enabled") is not False


def _write_account(store: "Store", acc_id: int, on: bool, rules: list[dict]) -> None:
    store.set_setting(f"marketsell:{acc_id}", json.dumps({"on": on, "rules": rules}))


def _sync(store: "Store", profile: dict, acc_id: int) -> None:
    """Grava na conta as regras do perfil; ela só vende com o perfil ligado e com alguma regra."""
    _write_account(store, acc_id, enabled(profile) and bool(profile["rules"]), profile["rules"])


def _stop_selling(store: "Store", acc_id: int) -> None:
    try:
        rules = json.loads(store.get_setting(f"marketsell:{acc_id}") or "{}").get("rules") or []
    except ValueError:
        rules = []
    _write_account(store, acc_id, False, rules)
    store.set_setting(f"saleprofile_active:{acc_id}", "")


def update(store: "Store", profile_id: int, name: str, rules: list[dict]) -> dict:
    profiles = load(store)
    p = next((x for x in profiles if x["id"] == profile_id), None)
    if p is None:
        raise SaleError("perfil de venda não encontrado", 404)
    p["name"], p["rules"] = _clean(name, rules, profiles, ignore_id=profile_id)
    _save(store, profiles)
    for acc_id in _users(store, profile_id):
        _sync(store, p, acc_id)
    return p


def set_enabled(store: "Store", profile_id: int, on: bool) -> dict:
    """Liga ou desliga de uma vez todas as vendas do perfil, sem perder as regras."""
    profiles = load(store)
    p = next((x for x in profiles if x["id"] == profile_id), None)
    if p is None:
        raise SaleError("perfil de venda não encontrado", 404)
    p["enabled"] = bool(on)
    _save(store, profiles)
    for acc_id in _users(store, profile_id):
        _sync(store, p, acc_id)
    return p


def confirm(store: "Store", acc_id: int, item_id: int, confirmed: dict, moeda: str) -> None:
    """Grava no perfil de venda da conta a confirmação dada num alerta de prejuízo (senão ela se perderia
    na próxima edição do perfil)."""
    raw = store.get_setting(f"saleprofile_active:{acc_id}")
    profiles = load(store)
    p = next((x for x in profiles if str(x["id"]) == raw), None)
    rule = next((r for r in p["rules"] if r["itemId"] == item_id and r.get("moeda", "gold") == moeda), None) if p else None
    if rule is None:
        return
    rule["confirmed"] = confirmed
    _save(store, profiles)
    for other in _users(store, p["id"]):
        _sync(store, p, other)


def delete(store: "Store", profile_id: int) -> None:
    profiles = load(store)
    if not any(p["id"] == profile_id for p in profiles):
        raise SaleError("perfil de venda não encontrado", 404)
    for acc_id in _users(store, profile_id):
        _stop_selling(store, acc_id)
    _save(store, [p for p in profiles if p["id"] != profile_id])


def apply(store: "Store", acc_id: int, profile_id: int) -> None:
    """Põe a conta no perfil de venda; `profile_id` 0 desliga a venda."""
    if store.get_account(acc_id) is None:
        raise SaleError("conta não encontrada", 404)
    if profile_id == 0:
        _stop_selling(store, acc_id)
        return
    p = next((x for x in load(store) if x["id"] == profile_id), None)
    if p is None:
        raise SaleError("perfil de venda não encontrado", 404)
    _sync(store, p, acc_id)
    store.set_setting(f"saleprofile_active:{acc_id}", str(profile_id))


def detach_if_edited(store: "Store", acc_id: int, rules: list[dict]) -> bool:
    """A pessoa mexeu nas regras da conta à mão: se agora diferem do perfil de venda escolhido, a conta sai do perfil.
    Antes ela continuava "no perfil" e a próxima edição (ou liga/desliga) do perfil regravava as regras antigas por cima
    da reserva que a pessoa tinha acabado de pôr."""
    raw = store.get_setting(f"saleprofile_active:{acc_id}")
    if not raw:
        return False
    p = next((x for x in load(store) if str(x["id"]) == raw), None)
    if p is not None and _same_rules(p["rules"], rules):
        return False
    store.set_setting(f"saleprofile_active:{acc_id}", "")
    return True


def _same_rules(a: list[dict], b: list[dict]) -> bool:
    def key(rules: list[dict]):
        return sorted(({k: v for k, v in r.items() if k != "confirmed"} for r in rules), key=lambda r: (r["itemId"], r.get("moeda", "gold")))
    return key(a) == key(b)


def custom_accounts(store: "Store") -> list[str]:
    """Contas vendendo com regras que não vieram de um perfil (configuradas antes dos perfis de venda)."""
    active = active_map(store)
    out = []
    for row in store.list_accounts():
        try:
            cfg = json.loads(store.get_setting(f"marketsell:{row['id']}") or "{}")
        except ValueError:
            continue
        if cfg.get("on") and cfg.get("rules") and f"acc{row['id']}" not in active:
            out.append(f"acc{row['id']}")
    return out


def active_map(store: "Store") -> dict[str, int]:
    ids = {p["id"] for p in load(store)}
    out: dict[str, int] = {}
    for row in store.list_accounts():
        raw = store.get_setting(f"saleprofile_active:{row['id']}")
        if raw.isdigit() and int(raw) in ids:
            out[f"acc{row['id']}"] = int(raw)
    return out
