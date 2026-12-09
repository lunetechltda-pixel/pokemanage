"""Rota de evolução por conta: "ao atingir o nível N, vá para a hunt H", em sequência.

Este módulo tem a regra pura (`decide`) e, mais abaixo, o executor por conta (`RouteRunner`).
O nível que dispara é o do Pokémon ativo; a hunt de destino só vale se o nível dela couber
no nível da conta (`estado["level"]`).
"""
from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class RouteDecision:
    action: str                      # "none" | "switch" | "blocked"
    step_id: int | None = None
    slug: str | None = None
    skipped: tuple[int, ...] = ()    # degraus anteriores já ultrapassados (marcar como feitos)
    reason: str = ""


def decide(steps: list[dict], pokemon_level: int | None, trainer_level: int,
           hunt_levels: dict[str, int]) -> RouteDecision:
    """Escolhe o degrau a cumprir agora: o ÚLTIMO não feito cujo nível já foi alcançado."""
    if pokemon_level is None:
        return RouteDecision("none")
    reached = [s for s in steps if not s["done"] and s["level"] <= pokemon_level]
    if not reached:
        return RouteDecision("none")
    target = reached[-1]
    skipped = tuple(s["id"] for s in reached[:-1])
    slug = target["slug"]
    if slug not in hunt_levels:
        return RouteDecision("blocked", target["id"], slug, skipped, f"hunt desconhecida: {slug}")
    need = hunt_levels[slug]
    if need > trainer_level:
        return RouteDecision("blocked", target["id"], slug, skipped,
                             f"a hunt {slug} exige nível {need} da conta (a conta está no {trainer_level})")
    return RouteDecision("switch", target["id"], slug, skipped)
