"""O XP da hunt vem do que o jogo informa em cada abate; o primeiro abate deixa no log quais campos vieram."""
import logging

from hunt import HuntManager


def kill(**fields):
    return {"t": "batalha", "ev": [{"k": "morte", "quem": "selvagem", "slot": 1, "nome": "Rattata", **fields}]}


def test_the_trainer_xp_of_each_kill_is_what_counts():
    hm = HuntManager("t", {}, [])
    hm.on_welcome()
    hm.handle_frame(kill(xpTreinador=100, xp=340, xpPokemon=340, ouro=5))
    hm.handle_frame(kill(xpTreinador=100, xp=340, ouro=5))
    assert hm.session.xp_ganho == 200 and hm.session.gold_ganho == 10 and hm.session.kills == 2


def test_the_first_kill_logs_which_fields_the_game_sent_and_only_once(caplog):
    hm = HuntManager("t", {}, [])
    hm.on_welcome()
    with caplog.at_level(logging.INFO, logger="hunt"):
        hm.handle_frame(kill(xpTreinador=100, xp=340, bonusXp=3.4))
        hm.handle_frame(kill(xpTreinador=100, xp=340, bonusXp=3.4))
    lines = [r.getMessage() for r in caplog.records if "campos do abate" in r.getMessage()]
    assert len(lines) == 1 and "bonusXp" in lines[0] and "xpTreinador" in lines[0]
