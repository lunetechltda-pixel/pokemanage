"""O formulário do editor de perfis e a tradução dele para os dados que `profiles.apply` entende.

O formulário é o que a tela mostra:
  potion    usar poção (qual e com quanto de HP) e comprar quando o estoque cair
  revive    usar Revive, proteger o Pokémon principal e comprar quando o estoque cair
  ball      qual bola, comprar quando o estoque cair (liga e desliga sozinho) e como jogar (mode: bot = uma bola por
            Pokémon derrotado, serve a qualquer conta; until = "Jogar até capturar" e nonstop = "Jogar sem parar",
            os dois do jogo, que só funcionam com VIP)
  keepPlaying  voltar à hunt sozinho depois de morrer ou reconectar
  hunt      modo de hunt (keep = não mexe; xp, gold, outland, species, drop, pokedex, bestiary) e os territórios
            que ele considera (regions; vazio = todos)
`id` None em poção/bola = a conta continua com a que está equipada.
"""
from __future__ import annotations

import copy

from maps import REGION_LABELS

from hunt_mode import BESTIARY_DEFAULT, DEFAULT_MAX_DEATHS, MODES as HUNT_MODES, bestiary_limits, clean_regions

MAX_STOCK = 100_000
PROTECT = ("off", "revive", "center")
BALL_MODES = ("bot", "until", "nonstop")

DEFAULT_FORM: dict = {
    "potion": {"use": True, "id": None, "hp": 40, "buy": True, "min": 20, "max": 200},
    "revive": {"use": True, "protect": "revive", "buy": False, "min": 5, "max": 20},
    "ball": {"id": None, "buy": True, "min": 20, "max": 200, "mode": "bot"},
    "keepPlaying": True,
    "hunt": {"mode": "xp", "species": "", "drop": "", "maxDeaths": DEFAULT_MAX_DEATHS,
             "bestiaryMin": BESTIARY_DEFAULT[0], "bestiaryMax": BESTIARY_DEFAULT[1], "regions": []},
}


def default_form() -> dict:
    return copy.deepcopy(DEFAULT_FORM)


def _part(form: dict, key: str) -> dict:
    raw = form.get(key)
    return {**DEFAULT_FORM[key], **(raw if isinstance(raw, dict) else {})}


def _int(value, what: str, low: int, high: int) -> int:
    try:
        n = int(value)
    except (TypeError, ValueError):
        raise ValueError(f"{what}: digite um número.") from None
    if not low <= n <= high:
        raise ValueError(f"{what}: use um valor de {low} a {high}.")
    return n


def _stock(part: dict, what: str) -> tuple[int, int]:
    low = _int(part["min"], f"{what} (mínimo)", 1, MAX_STOCK)
    high = _int(part["max"], f"{what} (completar até)", 1, MAX_STOCK)
    if part["buy"] and high <= low:
        raise ValueError(f"{what}: \"completar até\" precisa ser maior que o mínimo.")
    return low, high


def from_form(form: dict) -> dict:
    """Valida o formulário e devolve os dados do perfil. ValueError com a explicação quando algo não serve."""
    potion, revive, ball = _part(form, "potion"), _part(form, "revive"), _part(form, "ball")
    hunt = _part(form, "hunt")
    keep = bool(form.get("keepPlaying", True))

    hp = _int(potion["hp"], "HP para usar a poção", 5, 95)
    potion_id = int(potion["id"]) if potion["id"] else None
    ball_id = int(ball["id"]) if ball["id"] else None
    p_min, p_max = _stock(potion, "Compra de poção")
    r_min, r_max = _stock(revive, "Compra de Revive")
    b_min, b_max = _stock(ball, "Compra de bola")
    ball_mode = ball["mode"]
    if ball_mode not in BALL_MODES:
        raise ValueError("Modo de bola inválido.")
    protect = revive["protect"]
    if protect not in PROTECT:
        raise ValueError("Proteção do Pokémon principal inválida.")

    mode = hunt["mode"]
    if mode != "keep" and mode not in HUNT_MODES:
        raise ValueError("Modo de hunt inválido.")
    mode = "off" if mode == "keep" else mode
    target, drop = str(hunt["species"] or "").strip(), str(hunt["drop"] or "").strip()
    if mode == "species" and not target:
        raise ValueError("Escolha o Pokémon que a conta deve procurar.")
    if mode == "drop" and not drop:
        raise ValueError("Escolha o item que a conta deve procurar.")
    try:
        deaths = float(hunt["maxDeaths"])
    except (TypeError, ValueError):
        raise ValueError("Mortes por hora: digite um número.") from None
    if not 0 <= deaths <= 100:
        raise ValueError("O limite de mortes por hora vai de 0 a 100.")

    regions = clean_regions(hunt["regions"])
    if mode == "bestiary":
        low, high = bestiary_limits(hunt["bestiaryMin"], hunt["bestiaryMax"])
    else:
        low, high = BESTIARY_DEFAULT

    automation = {"autoPotion": bool(potion["use"]), "hpLimiar": hp / 100, "autoRevive": bool(revive["use"]),
                  "autoVoltarHunt": keep,
                  "autoBallAteCapturar": ball_mode == "until", "autoBallSemParar": ball_mode == "nonstop"}
    if potion_id:
        automation["potionIds"] = [potion_id]
    if ball_id:
        automation["ballIds"] = [ball_id]
    return {
        "automation": automation,
        "options": {
            "auto_catch": ball_mode == "bot",        # no modo do jogo quem joga a bola é o jogo: o bot não repete
            "auto_potion": bool(potion["buy"]), "potion_id": potion_id,
            "potion_restock_threshold": p_min, "potion_restock_max": p_max,
            "auto_ball_restock": bool(ball["buy"]), "ball_id": ball_id,
            "ball_restock_threshold": b_min, "ball_restock_max": b_max,
            "auto_revive_restock": bool(revive["buy"]),
            "revive_restock_threshold": r_min, "revive_restock_max": r_max,
        },
        "antiwipeMode": protect,
        "returnToHunt": keep,
        "huntMode": {"mode": mode, "maxDeaths": deaths, "species": target, "drop": drop,
                     "bestiaryMin": low, "bestiaryMax": high, "regions": regions},
        "captureFilter": {"mode": "all", "species": []},
    }


def to_form(data: dict) -> dict:
    """O formulário que representa um perfil salvo (inclusive os copiados de uma conta)."""
    form = default_form()
    auto, opts = data.get("automation") or {}, data.get("options") or {}
    for part, prefix, buy_key, max_default in (("potion", "potion", "auto_potion", 200),
                                               ("ball", "ball", "auto_ball_restock", 200),
                                               ("revive", "revive", "auto_revive_restock", 20)):
        f = form[part]
        f["buy"] = bool(opts.get(buy_key, f["buy"]))
        f["min"] = int(opts.get(f"{prefix}_restock_threshold") or f["min"])
        # perfis antigos compravam "mais N" (max 0): na tela isso vira "completar até mínimo + N"
        qty = int(opts.get(f"{prefix}_restock_qty") or 0)
        f["max"] = int(opts.get(f"{prefix}_restock_max") or 0) or (f["min"] + qty if qty else max_default)
    form["potion"]["use"] = bool(auto.get("autoPotion", form["potion"]["use"]))
    if auto.get("hpLimiar"):
        form["potion"]["hp"] = round(float(auto["hpLimiar"]) * 100)
    form["potion"]["id"] = opts.get("potion_id") or (auto.get("potionIds") or [None])[0]
    form["ball"]["id"] = opts.get("ball_id") or (auto.get("ballIds") or [None])[0]
    form["ball"]["mode"] = "until" if auto.get("autoBallAteCapturar") else "nonstop" if auto.get("autoBallSemParar") else "bot"
    form["revive"]["use"] = bool(auto.get("autoRevive", form["revive"]["use"]))
    form["revive"]["protect"] = data.get("antiwipeMode") or "off"
    form["keepPlaying"] = bool(data.get("returnToHunt", auto.get("autoVoltarHunt", form["keepPlaying"])))

    hunt = data.get("huntMode") or {}
    mode = hunt.get("mode")
    form["hunt"] = {"mode": mode if mode in HUNT_MODES and mode != "off" else "keep",
                    "species": hunt.get("species") or "", "drop": hunt.get("drop") or "",
                    "maxDeaths": hunt.get("maxDeaths", DEFAULT_MAX_DEATHS),
                    "bestiaryMin": hunt.get("bestiaryMin") or BESTIARY_DEFAULT[0],
                    "bestiaryMax": hunt.get("bestiaryMax") or BESTIARY_DEFAULT[1],
                    "regions": [r for r in hunt.get("regions") or [] if r in REGION_LABELS]}
    return form
