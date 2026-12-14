"""O que os Pokémon selvagens dropam hoje, com as mesmas regras do cliente do jogo.

O arquivo de espécies do site ainda traz o loot antigo, mas o jogo o troca ao carregar: cada selvagem
larga só as pedras dos seus tipos (shared/loot-pedras.mjs). Na Outland caem também os raros, e de
Unova para frente cai o Fragmento de Ovo Shiny, que depende do nível da área.

As chances seguem a escala do jogo: de 100.000 (200 = 0,2%)."""
from __future__ import annotations

from game_data import ITEM_NAMES, item_icon_path

STONE_BY_TYPE = {
    "NORMAL": "Sun Stone", "FIRE": "Fire Stone", "WATER": "Water Stone", "GRASS": "Leaf Stone",
    "ELECTRIC": "Thunder Stone", "ICE": "Ice Stone", "FIGHTING": "Punch Stone", "POISON": "Venom Stone",
    "GROUND": "Earth Stone", "FLYING": "Feather Stone", "PSYCHIC": "Enigma Stone", "BUG": "Cocoon Stone",
    "ROCK": "Rock Stone", "GHOST": "Darkness Stone", "DRAGON": "Ancient Stone", "DARK": "Darkness Stone",
    "STEEL": "Metal Stone", "FAIRY": "Heart Stone",
}

STAGE_CHANCE = (200, 350, 500)   # forma inicial, do meio, final (ou sem evolução)

# Espécies em que o jogo conta a linha evolutiva de outro jeito (ramificações, evoluções entre
# gerações e Hoenn). Conferido contra o próprio código do jogo.
_EXCEPTIONS = {
    200: "108 190 193 198 200 203 206 207 234 253 256 259 264 266 271 274 281 288 294 296 305 315 329 356 364 372 "
         "375 483 484 487 492 641 642 645 646 647 648 720 746 774 800 808 888 889 898 905 1017 8718",
    350: "106 107 135 136 196 197 199 414 424 429 430 463 469 470 471 472 478 700 718 809 842 899 900 937 981 982 "
         "1011 4103 4105 5110 5122 5199 6549 6628 6705 6713 8017 8413 8483 8484 8487 8492 8641 8642 8645 8646 8647 "
         "8648 8720 8745 8746 8774 8800 8888 8889 8898 8902 8905 9017 9413 9646 9745 9800 9898 12017",
    500: "262 269 277 279 284 286 291 301 308 310 317 319 321 323 326 332 334 340 342 344 346 348 354 358 362 367 "
         "866 1019 6706",
}
EXCEPTION_CHANCE = {int(i): chance for chance, ids in _EXCEPTIONS.items() for i in ids.split()}

OUTLAND_MIN, OUTLAND_MAX = 2001, 2059

# Raros da Outland: (nome, chance na Outland 1, ícone). Cada Outland mais alta multiplica a chance.
OUTLAND_RARE = (
    ("Boss Token", 10, "/img/itens/boss-token.png"),
    ("Fragmento de Chave", 0.4, "/img/itens/fragmento-chave.png"),
    ("Fragmento de Shiny Stone", 0.4, "/img/itens/shiny-stone.png"),
    ("Fragmento de Bicicleta", 0.4, "/img/itens/fragmento-bicicleta.png"),
    ("Osso do Sacrifício", 0.4, "/img/itens/rare-bone.png"),
)
_RARE_ICONS = {name: icon for name, _, icon in OUTLAND_RARE}

# Fragmento de Ovo Shiny: começa em 1/150.000 no nível 5.000 e sobe 4% a cada degrau (shared/ovo-shiny.mjs).
EGG_NAME = "Fragmento de Ovo Shiny"
EGG_ICON = "/img/itens/fragmento-ovo-shiny.png"
EGG_STEPS = (
    5000, 5400, 5900, 6400, 6950, 8000, 8600, 10000, 11250, 12750, 14350, 16000, 20000, 21200, 25000, 26150,
    27500, 28950, 30450, 35150, 40000, 42800, 46150, 49650, 53350, 64950, 75000, 84650, 95950, 108000,
    120550, 160300,
)

_ITEM_IDS = {name: iid for iid, name in ITEM_NAMES.items()}


def _outland(pid: int) -> bool:
    return OUTLAND_MIN <= pid < OUTLAND_MAX


def _depth(pid: int, near, seen: frozenset = frozenset()) -> int:
    """Quantos passos da linha evolutiva existem a partir de `pid` na direção de `near`."""
    if pid in seen:
        return 0
    return max((1 + _depth(n, near, seen | {pid}) for n in near(pid)), default=0)


def apply_loot(creatures: list[dict]) -> list[dict]:
    """Troca o loot de cada espécie pelo que o jogo realmente dropa. Altera e devolve a mesma lista."""
    by_id: dict[int, dict] = {}
    for c in creatures:
        by_id.setdefault(int(c["pokeId"]), c)
    after: dict[int, int] = {}
    before: dict[int, list[int]] = {}
    for pid, c in by_id.items():
        to = int(c.get("evolvesToId") or 0)
        if not _outland(pid) and to and to != pid and to in by_id:
            after[pid] = to
            before.setdefault(to, []).append(pid)

    def chance(pid: int) -> int:
        if pid in EXCEPTION_CHANCE:
            return EXCEPTION_CHANCE[pid]
        if _outland(pid):
            return STAGE_CHANCE[-1]
        back = _depth(pid, lambda i: before.get(i, ()))
        ahead = _depth(pid, lambda i: (after[i],) if i in after else ())
        if back + ahead == 0:
            return STAGE_CHANCE[-1]
        return STAGE_CHANCE[min(back, 2)]

    for c in creatures:
        pid = int(c["pokeId"])
        stones = dict.fromkeys(STONE_BY_TYPE.get(str(t).upper()) for t in (c.get("type1"), c.get("type2")) if t)
        loot = [{"name": s, "chance": chance(pid), "minCount": 1, "maxCount": 1} for s in stones if s]
        if _outland(pid):
            loot += [{"name": n, "chance": ch, "minCount": 1, "maxCount": 1} for n, ch, _ in OUTLAND_RARE]
        c["loot"] = loot
    return creatures


def view(loot: dict) -> dict:
    """Um drop como a tela mostra: {n: nome, p: chance em %, i: ícone, r: raro da Outland}."""
    name = loot["name"]
    iid = _ITEM_IDS.get(name)
    out = {"n": name, "p": round(float(loot.get("chance") or 0) / 1000, 6),
           "i": _RARE_ICONS.get(name) or (item_icon_path(iid) if iid else None)}
    if name in _RARE_ICONS:
        out["r"] = True
    return out


def egg_fragment_drop(hunt: dict) -> dict | None:
    """O drop que pertence à área e não à espécie, no mesmo formato de `view`."""
    level = hunt.get("nivel") or 0
    if hunt.get("area") == "outland" or level < EGG_STEPS[0]:
        return None
    step = sum(1 for s in EGG_STEPS if s <= level)
    return {"n": EGG_NAME, "p": round(100 / 150_000 * (1 + 0.04 * (step - 1)), 6), "i": EGG_ICON}
