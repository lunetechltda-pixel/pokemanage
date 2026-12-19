"""Aviso de captura: o que merece uma notificação quando um Pokémon é capturado.

O jogo só revela Shiny, IVs e nota DEPOIS da captura (o selvagem só mostra a espécie), então estes critérios
avisam, mas não decidem a bola: quem decide o arremesso é o filtro de espécies (capture_filter). Critérios (basta um):
  species   espécie da lista
  shiny     Pokémon Shiny
  p45       P4,5: nota 4,5 ou mais
  p4        P4: nota 4,0 ou mais (ou 4+ IVs perfeitos, como era antes)
  minGrade  nota mínima (0 a 10), digitada livremente: aceita vírgula ou ponto (3,8 / 4.3 / 4,5)
Config em `settings`: `capalert:{n}`. Nasce desligado e sem critérios.
"""
from __future__ import annotations

import json
import math

from game_data import POKEMON_NAMES
from notify import GOLD

MAX_SPECIES = 200
P4 = 4
P4_GRADE, P45_GRADE = 4.0, 4.5


def parse_grade(raw) -> float | None:
    """A nota digitada: "3,8", "4.3" ou número. None quando vazia; ValueError quando não é uma nota de 0 a 10."""
    if raw is None or (isinstance(raw, str) and not raw.strip()):
        return None
    if isinstance(raw, bool):
        raise ValueError("A nota mínima precisa ser um número de 0 a 10.")
    try:
        value = float(raw.strip().replace(",", ".")) if isinstance(raw, str) else float(raw)
    except (TypeError, ValueError):
        raise ValueError("A nota mínima precisa ser um número de 0 a 10 (ex.: 3,8).") from None
    if not math.isfinite(value) or not 0 <= value <= 10:
        raise ValueError("A nota mínima precisa ser um número de 0 a 10.")
    return round(value, 2)


def _shown(grade: float) -> str:
    return f"{grade:g}".replace(".", ",")


class CaptureAlerts:
    def __init__(self, store, index: int) -> None:
        self.store, self._key = store, f"capalert:{index}"

    def config(self) -> dict:
        try:
            raw = json.loads(self.store.get_setting(self._key) or "{}")
        except ValueError:
            raw = {}
        raw = raw if isinstance(raw, dict) else {}
        try:
            grade = parse_grade(raw.get("minGrade"))
        except ValueError:
            grade = None
        return {"on": bool(raw.get("on")), "species": [s for s in raw.get("species") or [] if isinstance(s, str)],
                "p4": bool(raw.get("p4")), "p45": bool(raw.get("p45")), "shiny": bool(raw.get("shiny")),
                "minGrade": grade}

    def configure(self, *, on: bool, species=(), p4: bool = False, shiny: bool = False, min_grade=None,
                  p45: bool = False) -> None:
        grade = parse_grade(min_grade)
        clean, seen = [], set()
        for s in species or []:
            n = str(s).strip()
            if n and n.casefold() not in seen:
                seen.add(n.casefold())
                clean.append(n)
        if len(clean) > MAX_SPECIES:
            raise ValueError(f"No máximo {MAX_SPECIES} espécies.")
        if on and not (clean or p4 or p45 or shiny or grade is not None):
            raise ValueError("Marque ao menos um critério (espécie, Shiny, P4, P4,5 ou nota) para ligar o aviso.")
        self.store.set_setting(self._key, json.dumps({"on": bool(on), "species": clean, "p4": bool(p4), "p45": bool(p45),
                                                       "shiny": bool(shiny), "minGrade": grade}, ensure_ascii=False))

    def reasons(self, pk: dict, grade: float | None, perfect: int) -> list[str]:
        """Por que este Pokémon capturado merece aviso (vazio = não avisa)."""
        cfg = self.config()
        if not cfg["on"]:
            return []
        out = []
        name = str(pk.get("name") or "").strip().casefold()
        if name and name in {s.casefold() for s in cfg["species"]}:
            out.append("espécie na lista")
        if cfg["shiny"] and pk.get("shiny"):
            out.append("Shiny")
        if cfg["p45"] and grade is not None and grade >= P45_GRADE:
            out.append("P4,5")
        if cfg["p4"] and (perfect >= P4 or (grade is not None and grade >= P4_GRADE)):
            out.append("P4")
        if cfg["minGrade"] is not None and grade is not None and grade >= cfg["minGrade"]:
            out.append(f"nota {_shown(cfg['minGrade'])} ou mais")
        return out


def attach(conn, store) -> CaptureAlerts:
    """Liga o aviso à conta: cada Pokémon capturado e avaliado passa por aqui e, se bater, vira notificação."""
    alerts = CaptureAlerts(store, conn.acc.index)
    conn.capalerts = alerts

    def on_pokemon(pk: dict, grade: float | None, perfect: int) -> bool:
        pk = {**pk, "name": pk.get("name") or POKEMON_NAMES.get(pk.get("speciesId")) or ""}
        why = alerts.reasons(pk, grade, perfect)
        if not why:
            return False
        shiny = " ✨ Shiny" if pk.get("shiny") else ""
        note = f", nota {_shown(grade)}" if grade is not None else ""
        conn.notifier.send(conn.acc.nick, f"🎯 Capturou **{pk['name'] or 'um Pokémon'}**{shiny}{note}. Motivo: {', '.join(why)}.", GOLD)
        return True                          # também entra no contador do cartão ("Meus avisos")

    conn.captures.on_pokemon = on_pokemon
    return alerts
