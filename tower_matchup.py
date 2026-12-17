"""Quem da equipe entra em campo contra os Pokémon de um andar da Torre.

Os painéis do jogo mostram, por Pokémon do andar, o tipo, "Forte contra", "Fraco contra" e "Resiste a" (x2, x0,5).
Aqui a mesma conta é feita para a equipe da conta, na ordem que a pessoa pediu:

1. Quem NÃO tem fraqueza contra os tipos do andar (nenhum tipo dos inimigos acerta em cheio, x2 ou mais).
2. Entre eles, quem tem a maior vantagem de ataque contra os inimigos do andar (o melhor tipo próprio contra cada
   inimigo; a média entre os inimigos). Ex.: andar 2 (Wynaut/Wobbuffet, Psychic): um Dark ganha de um Normal.
3. Se ninguém escapa da fraqueza, o que apanha menos (menor multiplicador, depois menos tipos que o acertam em
   cheio) e, no empate, a maior vantagem.
Desempate final: o maior poder. Pokémon desmaiado nunca é escolhido.

Só calcula: quem manda `team.active` é `tower_raid.py`, e só com a opção ligada.
"""
from __future__ import annotations

TYPES = ("NORMAL", "FIRE", "WATER", "ELECTRIC", "GRASS", "ICE", "FIGHTING", "POISON", "GROUND", "FLYING",
         "PSYCHIC", "BUG", "ROCK", "GHOST", "DRAGON", "DARK", "STEEL", "FAIRY")

# atacante -> (forte contra, fraco contra, sem efeito em): a mesma tabela de web/src/lib/typeChart.ts
CHART: dict[str, tuple[tuple[str, ...], tuple[str, ...], tuple[str, ...]]] = {
    "NORMAL": ((), ("ROCK", "STEEL"), ("GHOST",)),
    "FIRE": (("GRASS", "ICE", "BUG", "STEEL"), ("FIRE", "WATER", "ROCK", "DRAGON"), ()),
    "WATER": (("FIRE", "GROUND", "ROCK"), ("WATER", "GRASS", "DRAGON"), ()),
    "ELECTRIC": (("WATER", "FLYING"), ("ELECTRIC", "GRASS", "DRAGON"), ("GROUND",)),
    "GRASS": (("WATER", "GROUND", "ROCK"), ("FIRE", "GRASS", "POISON", "FLYING", "BUG", "DRAGON", "STEEL"), ()),
    "ICE": (("GRASS", "GROUND", "FLYING", "DRAGON"), ("FIRE", "WATER", "ICE", "STEEL"), ()),
    "FIGHTING": (("NORMAL", "ICE", "ROCK", "DARK", "STEEL"), ("POISON", "FLYING", "PSYCHIC", "BUG", "FAIRY"), ("GHOST",)),
    "POISON": (("GRASS", "FAIRY"), ("POISON", "GROUND", "ROCK", "GHOST"), ("STEEL",)),
    "GROUND": (("FIRE", "ELECTRIC", "POISON", "ROCK", "STEEL"), ("GRASS", "BUG"), ("FLYING",)),
    "FLYING": (("GRASS", "FIGHTING", "BUG"), ("ELECTRIC", "ROCK", "STEEL"), ()),
    "PSYCHIC": (("FIGHTING", "POISON"), ("PSYCHIC", "STEEL"), ("DARK",)),
    "BUG": (("GRASS", "PSYCHIC", "DARK"), ("FIRE", "FIGHTING", "POISON", "FLYING", "GHOST", "STEEL", "FAIRY"), ()),
    "ROCK": (("FIRE", "ICE", "FLYING", "BUG"), ("FIGHTING", "GROUND", "STEEL"), ()),
    "GHOST": (("PSYCHIC", "GHOST"), ("DARK",), ("NORMAL",)),
    "DRAGON": (("DRAGON",), ("STEEL",), ("FAIRY",)),
    "DARK": (("PSYCHIC", "GHOST"), ("FIGHTING", "DARK", "FAIRY"), ()),
    "STEEL": (("ICE", "ROCK", "FAIRY"), ("FIRE", "WATER", "ELECTRIC", "STEEL"), ()),
    "FAIRY": (("FIGHTING", "DRAGON", "DARK"), ("FIRE", "POISON", "STEEL"), ()),
}


def norm_types(raw) -> list[str]:
    """Tipos em maiúsculas, só os que existem, sem repetir."""
    if isinstance(raw, str):
        raw = [raw]
    if not isinstance(raw, (list, tuple)):
        return []
    return [t for t in dict.fromkeys(str(x).strip().upper() for x in raw if isinstance(x, str)) if t in CHART]


def multiplier(atk: str, defenders: list[str]) -> float:
    """Quanto um golpe do tipo `atk` rende contra um defensor de 1 ou 2 tipos (0, 0,25, 0,5, 1, 2 ou 4)."""
    row = CHART.get(atk)
    if row is None:
        return 1.0
    m = 1.0
    for d in defenders:
        if d in row[2]:
            return 0.0
        if d in row[0]:
            m *= 2
        elif d in row[1]:
            m *= 0.5
    return m


def enemy_attack_types(enemies: list[list[str]]) -> list[str]:
    return list(dict.fromkeys(t for e in enemies for t in e))


def evaluate(mon_types: list[str], enemies: list[list[str]]) -> dict:
    """`weak`: tipos dos inimigos que acertam este Pokémon em cheio; `worst`: o pior multiplicador que ele leva;
    `advantage`: média, entre os inimigos, do melhor multiplicador que o Pokémon consegue contra cada um."""
    hits = {a: multiplier(a, mon_types) for a in enemy_attack_types(enemies)}
    weak = sorted(a for a, m in hits.items() if m > 1)
    adv = [max((multiplier(t, e) for t in mon_types), default=1.0) for e in enemies]
    return {"weak": weak, "worst": max(hits.values(), default=1.0),
            "advantage": sum(adv) / len(adv) if adv else 1.0}


def rank(team: list[dict], enemies: list[list[str]]) -> list[dict]:
    """A equipe viva, do melhor para o pior contra `enemies` (lista de tipos por inimigo)."""
    enemies = [e for e in (norm_types(x) for x in enemies) if e]
    rows = []
    for p in team:
        if not isinstance(p, dict) or (p.get("hp") or 0) <= 0:
            continue
        types = norm_types(p.get("tipos") or p.get("types"))
        if not types:
            continue
        rows.append({"pokemon": p, "types": types, **evaluate(types, enemies)})
    power = lambda r: -(r["pokemon"].get("poder") or 0)  # noqa: E731
    safe = sorted((r for r in rows if not r["weak"]), key=lambda r: (-r["advantage"], power(r)))
    exposed = sorted((r for r in rows if r["weak"]), key=lambda r: (r["worst"], len(r["weak"]), -r["advantage"], power(r)))
    return safe + exposed


def pick(team: list[dict], enemies: list[list[str]]) -> dict | None:
    """O melhor da equipe contra os inimigos (ou None quando não há tipos de inimigo ou ninguém vivo com tipos)."""
    if not any(norm_types(e) for e in enemies):
        return None
    ranked = rank(team, enemies)
    return ranked[0] if ranked else None
