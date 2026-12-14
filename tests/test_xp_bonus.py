"""O bônus de XP ativo da conta, lido do estado do jogo (VIP, guilda, boost da guilda, Twitch e evento)."""
from xp_bonus import compute

NOW = 1_000_000


def estado(**kw):
    base = {"servidorAgora": NOW, "loja": {"vipAte": NOW + 5_000}, "guildBonusPct": 5, "guild": {"boostAte": NOW + 1},
            "evento": {"xpTreinadorPct": 10, "xpPokemonPct": 20}, "twitch": {"assistindo": True, "pctAtual": 25}}
    base.update(kw)
    return base


def test_a_conta_sem_nada_tem_bonus_zero():
    b = compute({}, NOW)
    assert b["trainerPct"] == 0 and b["pokemonPct"] == 0
    assert not b["vip"] and not b["guildBoost"] and b["guildRankPct"] == 0 and b["twitchPct"] == 0


def test_os_bonus_se_multiplicam_como_no_jogo():
    b = compute(estado(), NOW)
    # 1,5 (VIP) × 1,05 (guilda) × 1,1 (boost) × 1,25 (Twitch) × 1,10 (evento do treinador) = 2,3821875
    assert b["trainerPct"] == 138.2
    # o evento do Pokémon é outro: 1,5 × 1,05 × 1,1 × 1,25 × 1,20
    assert b["pokemonPct"] == 159.9
    assert b["vip"] and b["guildBoost"] and b["guildRankPct"] == 5 and b["twitchPct"] == 25 and b["eventTrainerPct"] == 10


def test_vip_e_boost_vencidos_nao_contam():
    b = compute(estado(loja={"vipAte": NOW - 1}, guild={"boostAte": NOW - 1}), NOW)
    assert not b["vip"] and not b["guildBoost"]
    assert b["trainerPct"] == 44.4          # 1,05 × 1,25 × 1,10 = 1,44375


def test_o_twitch_so_vale_assistindo():
    off = compute(estado(twitch={"assistindo": False, "pctAtual": 25}), NOW)
    assert off["twitchPct"] == 0
    no_flag = compute(estado(twitch={"pct": 12.5}), NOW)
    assert no_flag["twitchPct"] == 12.5
    assert compute(estado(twitch=None), NOW)["twitchPct"] == 0


def test_dados_estranhos_nao_quebram():
    b = compute({"guildBonusPct": "x", "evento": "?", "twitch": 3, "loja": None, "guild": []}, NOW)
    assert b["trainerPct"] == 0


def test_o_cartao_da_conta_leva_o_bonus_de_xp():
    import telemetry
    from config import AccountConfig, Settings
    from connection import AccountConnection

    acc = AccountConfig(index=3, nick="Misty", token="tok_" + "a" * 20, device_id="dev-12345678", proxy=None)
    conn = AccountConnection(acc, Settings("wss://x.example", frozenset({4001}), []))
    conn.estado.update({"level": 30, "loja": {"vipAte": 9_999_999_999_999}, "guildBonusPct": 10})
    card = telemetry.account_snapshot(conn)
    assert card["xpBonus"]["trainerPct"] == 65.0                # 1,5 × 1,10
    assert card["xpBonus"]["vip"] is True and card["xpBonus"]["guildRankPct"] == 10
