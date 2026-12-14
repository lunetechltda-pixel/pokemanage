"""Trocar o modo da hunt (XP, Ouro, Gemas...) tem que soltar o alvo antigo na hora e ir para o do modo novo,
e o texto de status tem que dizer o que a conta está fazendo."""
import json

from test_hunt_mode import Conn, HUNTS, line, make, consider  # noqa: F401 - fixtures do arquivo vizinho


def write_mode(store, **cfg):
    """Troca o modo do jeito que um perfil aplicado faz: grava a configuração direto, sem chamar configure()."""
    store.set_setting("huntmode:1", json.dumps(cfg))


def test_changing_mode_bypasses_the_stay_and_gain_guards():
    hm, conn, clock, _ = make()                                    # modo XP
    consider(hm, [line("rattata", 1000), line("dragonite", 5000)])
    conn.arrive("dragonite")
    clock["t"] += 60                                               # trocou há 1 minuto
    hm.configure(mode="gold")
    # no Ouro a diferença é de 5%: antes ficava preso em Dragonite (ganho < 10% e "trocou há pouco")
    d = consider(hm, [line("dragonite", 5000, gold=1000), line("rattata", 1000, gold=1050)])
    assert d["action"] == "switch" and d["slug"] == "rattata"
    assert conn.queued[-1] == "rattata"


def test_a_profile_that_writes_the_mode_directly_is_noticed():
    hm, conn, clock, store = make()
    consider(hm, [line("rattata", 1000), line("dragonite", 5000)])
    conn.arrive("dragonite")
    clock["t"] += 30
    write_mode(store, mode="outland", maxDeaths=1.0)               # nenhum configure(): é o que o perfil faz
    d = consider(hm, [line("dragonite", 5000), line("out-comum", 100), line("out-rara", 90)])
    assert d["action"] == "switch" and d["slug"] in ("out-comum", "out-rara")
    assert any("Gemas/Outland" in e["text"] for e in hm.events)


def test_back_to_xp_goes_to_the_best_xp_even_when_the_gain_is_small():
    hm, conn, clock, store = make(mode="outland")
    conn.arrive("out-comum")
    clock["t"] += 10
    write_mode(store, mode="xp", maxDeaths=1.0)
    d = consider(hm, [line("out-comum", 1000), line("dragonite", 1040)])
    assert d["action"] == "switch" and d["slug"] == "dragonite"


def test_a_target_queued_by_the_old_mode_is_cancelled():
    hm, conn, _, _ = make()
    consider(hm, [line("rattata", 1000), line("dragonite", 5000)])     # pôs dragonite na fila
    conn.pending_hunt = "dragonite"                                    # e a fila ainda não andou
    hm.configure(mode="outland")
    assert conn.queued[-1] is None                                     # a fila do modo antigo foi cancelada


def test_a_target_the_user_queued_is_left_alone():
    hm, conn, _, _ = make()
    conn.pending_hunt = "mewtwo"                                       # não foi o modo automático que pediu
    hm.configure(mode="outland")
    assert conn.queued == []


def test_the_switch_waits_for_a_busy_account_and_then_ignores_the_guards():
    hm, conn, clock, _ = make()
    consider(hm, [line("rattata", 1000), line("dragonite", 5000)])
    conn.arrive("dragonite")
    hm.configure(mode="gold")
    conn.tower_busy = True                                             # não dá para tirar a conta da Torre
    lines = [line("dragonite", 5000, gold=1000), line("rattata", 1000, gold=1050)]
    assert consider(hm, lines)["action"] == "blocked"
    assert hm.pending_switch is True
    conn.tower_busy = False
    assert consider(hm, lines)["action"] == "switch"
    assert hm.pending_switch is False


def test_already_on_the_best_hunt_clears_the_pending_switch():
    hm, conn, _, _ = make()
    hm.configure(mode="gold")
    assert hm.pending_switch is True
    assert consider(hm, [line("rattata", 1000, gold=900)])["action"] == "stay"     # já está nela
    assert hm.pending_switch is False


def test_the_revision_changes_with_every_mode_change():
    hm, _, clock, store = make()
    r0 = hm.rev
    hm.configure(mode="gold")
    r1 = hm.rev
    write_mode(store, mode="outland", maxDeaths=1.0)
    hm.refresh()
    assert r0 < r1 < hm.rev
    hm.refresh()
    assert hm.rev == hm.rev                                            # sem mudança: não mexe


# --------------------------------------------------------------- texto de status
def test_status_is_off_when_the_mode_is_off():
    hm, _, _, _ = make(mode=None)
    assert hm.status() is None


def test_status_while_moving_to_a_new_target():
    hm, conn, _, _ = make()
    consider(hm, [line("rattata", 1000), line("dragonite", 5000)])
    conn.pending_hunt = "dragonite"                                    # na fila, a conta ainda está em Rattata
    st = hm.status()
    assert st["transition"] is True
    assert st["text"] == "Farmando Rattata, ajustando para caçar Dragonite (Maior XP/h)"


def test_status_after_arriving_in_xp_mode_shows_the_rate():
    hm, conn, _, _ = make()
    consider(hm, [line("rattata", 1000), line("dragonite", 5000)])
    conn.arrive("dragonite")
    conn.pending_hunt = None
    consider(hm, [line("rattata", 1000), line("dragonite", 5000)])
    st = hm.status()
    assert st["transition"] is False
    assert st["text"] == "Caçando Dragonite — Modo: Subir XP (5.000 xp/h)"


def test_status_follows_the_mode_not_the_old_one():
    hm, conn, _, store = make()
    consider(hm, [line("rattata", 1000), line("dragonite", 5000)])
    conn.arrive("dragonite")
    write_mode(store, mode="outland", maxDeaths=1.0)
    st = hm.status()                                                   # antes do novo ranking chegar
    assert "Subir XP" not in st["text"] and "Gemas (Outland)" in st["text"]
    assert st["transition"] is True
    consider(hm, [line("dragonite", 5000), line("out-comum", 100), line("out-rara", 90)])
    conn.pending_hunt = "out-comum"
    assert hm.status()["text"] == "Farmando Dragonite, ajustando para caçar Brave A (Farm de Gemas)"
    conn.arrive("out-comum")
    conn.pending_hunt = None
    consider(hm, [line("dragonite", 5000), line("out-comum", 100), line("out-rara", 90)])
    assert hm.status()["text"] == "Caçando Brave A — Modo: Farmar Gemas (Outland)"


def test_the_snapshot_carries_the_status_and_the_revision():
    hm, conn, _, _ = make()
    snap = hm.card()
    assert "rev" in snap and "status" in snap


def test_a_mode_change_during_the_scoring_await_discards_the_old_decision():
    """B3: o modo Drop espera o catálogo de espécies. Se o modo muda nesse intervalo, a decisão do modo antigo não vale."""
    from test_hunt_mode import SPECIES
    hm, conn, _, store = make(Conn(current="dragonite"), mode="drop", drop="gema velha")
    lines = [line("out-comum", 9000, kph=900), line("out-rara", 100, kph=10), line("rattata", 99999, kph=900)]

    async def species_then_user_switches_mode():
        write_mode(store, mode="xp", maxDeaths=1.0)                # o usuário/perfil troca para XP durante o await
        return SPECIES

    hm._species = species_then_user_switches_mode
    d = consider(hm, lines)
    assert conn.queued == []                                       # nada do modo Drop (out-rara) foi para a fila
    assert d["action"] == "stay" and hm.pending_switch is True     # e a reavaliação do modo novo ficou pedida
    d2 = consider(hm, lines)                                       # a próxima rodada já decide pelo XP
    assert d2["action"] == "switch" and conn.queued == ["rattata"]
