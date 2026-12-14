"""Bônus de XP ativo da conta, lido do `estado` que o jogo manda (o mesmo que o cliente de referência calcula).

O XP ganho é multiplicado por: VIP (×1,5), bônus de ranking da guilda (+N%), boost da guilda (×1,1, enquanto
não vence), Twitch (+N%, só assistindo) e o evento ativo (+N%, um valor para o treinador e outro para o Pokémon).
O total é (produto − 1) × 100: sem nada ativo, 0; VIP sozinho, 50.
"""
from __future__ import annotations

VIP_FACTOR = 1.5
GUILD_BOOST_FACTOR = 1.1


def _num(value) -> float:
    return float(value) if isinstance(value, (int, float)) and not isinstance(value, bool) else 0.0


def _dict(value) -> dict:
    return value if isinstance(value, dict) else {}


def compute(estado: dict, now_ms: int | float) -> dict:
    """{trainerPct, pokemonPct, vip, guildRankPct, guildBoost, twitchPct, eventTrainerPct, eventPokemonPct}.
    `now_ms` é a hora atual do servidor (VIP e boost têm hora de vencimento)."""
    vip = _num(_dict(estado.get("loja")).get("vipAte")) > now_ms
    guild_rank = max(0.0, _num(estado.get("guildBonusPct")))
    boost = _num(_dict(estado.get("guild")).get("boostAte")) > now_ms
    twitch_raw = _dict(estado.get("twitch"))
    watching = twitch_raw.get("assistindo")
    if watching is False:
        twitch = 0.0
    else:
        twitch = max(0.0, _num(twitch_raw.get("pctAtual")) or _num(twitch_raw.get("pct")))
    event = _dict(estado.get("evento"))
    ev_trainer = max(0.0, _num(event.get("xpTreinadorPct")))
    ev_pokemon = max(0.0, _num(event.get("xpPokemonPct")))

    base = (VIP_FACTOR if vip else 1.0) * (1 + guild_rank / 100) * (GUILD_BOOST_FACTOR if boost else 1.0) * (1 + twitch / 100)

    def pct(event_pct: float) -> float:
        return round((base * (1 + event_pct / 100) - 1) * 100, 1)

    return {"trainerPct": pct(ev_trainer), "pokemonPct": pct(ev_pokemon), "vip": vip, "guildRankPct": guild_rank,
            "guildBoost": boost, "twitchPct": twitch, "eventTrainerPct": ev_trainer, "eventPokemonPct": ev_pokemon}
