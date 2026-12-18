"""Vantagem do andar de chefe da Torre (10, 20, 30…): quem recebe o quê, na ordem que a pessoa definiu.

No chefe o jogo oferece três vantagens (modal com cerca de 17 s e "Curar a equipe" como padrão):

  reviver  volta um Pokémon caído com 5% da vida
  curar    +15% da vida máxima de cada Pokémon de pé
  aoe      os golpes de um Pokémon acertam o alvo e os 8 quadrados em volta até o fim da subida

A configuração (`boss`) tem três blocos que se escolhe a ordem de avaliação (`order`). Cada bloco olha a equipe por
SLOT (1 a 5, a posição do Pokémon na equipe):

  revive  `slots` marcados e `order` (a ordem em que revive quem estiver caído; slot desmarcado nunca recebe)
  heal    `slots` marcados e `pct`: só cura se algum marcado estiver vivo com vida ≤ pct% da máxima
  aoe     `slots` marcados, `order` e `limit` (quantos Pokémon podem receber o buff na subida)

`plan` devolve as tentativas em ordem. A última é sempre "curar a equipe" (a rede de segurança): se nenhuma das outras
servir, se o jogo recusar ou se o tempo do modal estiver acabando, a Torre nunca fica parada.

Este módulo só decide; quem manda o quadro ao jogo é o tower_raid.py.
"""
from __future__ import annotations

import re

BLOCKS = ("reviver", "curar", "aoe")
SLOTS = (1, 2, 3, 4, 5)
DEFAULT_BOSS: dict = {
    "on": False,
    "order": list(BLOCKS),
    "revive": {"slots": [], "order": list(SLOTS)},
    "heal": {"slots": list(SLOTS), "pct": 100},
    "aoe": {"slots": [], "order": list(SLOTS), "limit": 5},
}
_KIND = (("reviver", re.compile(r"reviv", re.I)), ("aoe", re.compile(r"aoe|3x3|3×3|area|área", re.I)),
         ("curar", re.compile(r"^cura$|cura|heal", re.I)))


def kind_of(option: str) -> str | None:
    """Qual dos três blocos a opção do jogo (pelo id) atende."""
    for kind, pattern in _KIND:
        if pattern.search(option or ""):
            return kind
    return None


def _slots(raw, what: str) -> list[int]:
    if not isinstance(raw, list) or any(isinstance(s, bool) or s not in SLOTS for s in raw):
        raise ValueError(f"{what}: os slots vão de 1 a 5.")
    return sorted(set(raw))


def _order(raw, what: str) -> list[int]:
    """A ordem de prioridade: uma permutação dos slots 1 a 5 (o que faltar entra no fim, na ordem natural)."""
    if not isinstance(raw, list) or any(isinstance(s, bool) or s not in SLOTS for s in raw):
        raise ValueError(f"{what}: a ordem usa só os slots de 1 a 5.")
    seen = list(dict.fromkeys(raw))
    return seen + [s for s in SLOTS if s not in seen]


def clean(raw) -> dict:
    """Completa e valida a configuração do chefe; ValueError com a explicação em português."""
    base = DEFAULT_BOSS
    raw = raw if isinstance(raw, dict) else {}
    order = raw.get("order", base["order"])
    if not isinstance(order, list) or sorted(order) != sorted(BLOCKS):
        raise ValueError("A ordem do chefe deve trazer os três blocos: reviver, curar e AoE.")
    revive, heal, aoe = (raw.get(k) if isinstance(raw.get(k), dict) else {} for k in ("revive", "heal", "aoe"))
    pct = heal.get("pct", base["heal"]["pct"])
    if isinstance(pct, bool) or not isinstance(pct, int) or not 1 <= pct <= 100:
        raise ValueError("A vida para curar vai de 1% a 100%.")
    limit = aoe.get("limit", base["aoe"]["limit"])
    if isinstance(limit, bool) or not isinstance(limit, int) or not 1 <= limit <= len(SLOTS):
        raise ValueError("O limite do AoE 3×3 vai de 1 a 5 Pokémon.")
    return {
        "on": bool(raw.get("on", False)),
        "order": list(order),
        "revive": {"slots": _slots(revive.get("slots", base["revive"]["slots"]), "Reviver"),
                   "order": _order(revive.get("order", base["revive"]["order"]), "Reviver")},
        "heal": {"slots": _slots(heal.get("slots", base["heal"]["slots"]), "Curar"), "pct": pct},
        "aoe": {"slots": _slots(aoe.get("slots", base["aoe"]["slots"]), "AoE 3×3"),
                "order": _order(aoe.get("order", base["aoe"]["order"]), "AoE 3×3"), "limit": limit},
    }


def _slot_mon(team: list[dict], slot: int) -> dict | None:
    return team[slot - 1] if 0 < slot <= len(team) else None


def _alive(p: dict | None) -> bool:
    return p is not None and (p.get("hp") or 0) > 0


def _hp_pct(p: dict) -> float:
    top = p.get("maxHp") or 0
    return 0.0 if top <= 0 else (p.get("hp") or 0) * 100 / top


def plan(cfg: dict, team: list[dict], options: dict[str, str], buffed: set[int] | None = None,
         refused: set[tuple[str, int | None]] | None = None) -> list[dict]:
    """As tentativas em ordem de prioridade: {"block", "option", "pokemon" (id ou None), "why"}.

    `team` é a equipe em ordem de slot (anti_wipe.team_of); `options` mapeia o bloco ao id da opção que o jogo oferece
    ("curar" → "cura"); `buffed` são os Pokémon que já levaram o AoE nesta subida; `refused` o que o jogo já recusou.
    """
    buffed, refused = buffed or set(), refused or set()
    out: list[dict] = []

    def ok(block: str, pid) -> bool:
        return bool(options.get(block)) and (options[block], pid) not in refused

    def add(block: str, pid, why: str) -> None:
        out.append({"block": block, "option": options[block], "pokemon": pid, "why": why})

    for block in cfg["order"]:
        if block == "reviver":
            rv = cfg["revive"]
            for slot in (s for s in rv["order"] if s in rv["slots"]):
                mon = _slot_mon(team, slot)
                if mon is not None and not _alive(mon) and ok("reviver", mon.get("id")):
                    add("reviver", mon.get("id"), f"slot {slot} ({mon.get('nome')}) caído")
                    break
        elif block == "curar":
            hl = cfg["heal"]
            hurt = [s for s in hl["slots"] if _alive(_slot_mon(team, s)) and (_hp_pct(_slot_mon(team, s)) <= hl["pct"] or not (_slot_mon(team, s).get("maxHp") or 0))]
            if hurt and ok("curar", None):
                add("curar", None, f"slot {hurt[0]} com a vida em {hl['pct']}% ou menos")
        elif block == "aoe":
            ao = cfg["aoe"]
            if len(buffed) >= ao["limit"]:
                continue
            for slot in (s for s in ao["order"] if s in ao["slots"]):
                mon = _slot_mon(team, slot)
                if _alive(mon) and mon.get("id") not in buffed and ok("aoe", mon.get("id")):
                    add("aoe", mon.get("id"), f"AoE 3×3 no slot {slot} ({mon.get('nome')})")
                    break
    heal = options.get("curar")
    if heal and not any(a["option"] == heal and a["pokemon"] is None for a in out):   # a rede de segurança nunca é barrada
        out.append({"block": "curar", "option": heal, "pokemon": None, "why": "rede de segurança: curar a equipe"})
    return out
