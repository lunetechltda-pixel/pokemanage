import pytest

from anti_wipe import AntiWipe
from test_routes import rig  # noqa: F401  (fixture: conexão online sem rede)

FOCUS, WEAK = 1, 2


@pytest.fixture
def aw(rig):  # noqa: F811
    rig.conn.estado.update(
        huntSlug="onix", noCentro=False, activeId=FOCUS,
        automation={"autoRevive": True},
        pokemons=[{"id": FOCUS, "nome": "Charizard", "level": 100, "hp": 500, "maxHp": 500, "slot": 0},
                  {"id": WEAK, "nome": "Rattata", "level": 5, "hp": 20, "maxHp": 20, "slot": 1}])
    rig.store.set_setting(f"focus_id:{rig.acc_id}", str(FOCUS))
    rig.aw = AntiWipe(rig.conn, rig.store, clock=lambda: rig.t[0], grace_s=3.0, retry_s=4.0)
    return rig


def _mode(r, m):
    r.store.set_setting(f"antiwipe_mode:{r.acc_id}", m)


def _kill(r):
    r.conn.estado["pokemons"][0]["hp"] = 0


def test_off_by_default_does_nothing(aw):
    _kill(aw)
    assert aw.aw.tick() is None


def test_no_focus_does_nothing(aw):
    _mode(aw, "center")
    aw.store.set_setting(f"focus_id:{aw.acc_id}", "")
    _kill(aw)
    assert aw.aw.tick() is None


def test_center_mode_goes_to_center_immediately_then_heals_then_resumes(aw):
    _mode(aw, "center")
    assert aw.aw.tick() is None                      # vivo: nada
    _kill(aw)
    assert aw.aw.tick() == "go_center"
    assert aw.aw.tick() is None                      # espera chegar
    aw.conn.estado["noCentro"] = True
    assert aw.aw.tick() == "heal"
    assert aw.aw.tick() is None                      # espera a cura
    aw.conn.estado["pokemons"][0]["hp"] = 500
    assert aw.aw.tick() == "resume:onix"
    assert aw.aw.tick() is None                      # uma vez só


def test_center_mode_gives_up_combat_if_center_not_reached(aw):
    _mode(aw, "center")
    _kill(aw)
    assert aw.aw.tick() == "go_center"
    aw.t[0] += 4.5
    assert aw.aw.tick() == "give_up"
    aw.t[0] += 10
    assert aw.aw.tick() is None                      # não insiste


def test_revive_mode_waits_then_recovers_when_focus_returns(aw):
    _mode(aw, "revive")
    _kill(aw)
    assert aw.aw.tick() is None                      # espera o Revive do jogo
    aw.conn.estado["pokemons"][0]["hp"] = 250
    assert aw.aw.tick() is None
    assert aw.aw.state == "idle"


def test_revive_mode_falls_back_to_center_when_revive_does_not_happen(aw):
    _mode(aw, "revive")
    _kill(aw)
    aw.conn.estado["activeId"] = WEAK                # o fraco entrou
    assert aw.aw.tick() is None
    aw.t[0] += 3.5
    assert aw.aw.tick() == "go_center"


def test_revive_mode_turns_on_game_revive_when_off(aw):
    _mode(aw, "revive")
    aw.conn.estado["automation"] = {"autoRevive": False}
    assert aw.aw.tick() == "enable_revive"
    assert aw.aw.tick() is None                      # não repete em seguida
    aw.t[0] += 10
    assert aw.aw.tick() == "enable_revive"           # mas confere de novo depois


def test_died_and_game_already_sent_to_center_heals_and_resumes(aw):
    _mode(aw, "revive")
    aw.aw.tick()
    _kill(aw)
    aw.conn.estado["noCentro"] = True
    assert aw.aw.tick() == "heal"


def test_focus_not_in_team_is_reported_once(aw):
    _mode(aw, "center")
    aw.store.set_setting(f"focus_id:{aw.acc_id}", "99")
    assert aw.aw.tick() is None
    assert aw.aw.tick() is None
    assert sum("não está na equipe" in e["text"] for e in aw.aw.events) == 1


def test_offline_does_nothing(aw):
    from connection import State
    _mode(aw, "center")
    _kill(aw)
    aw.conn.state = State.DISCONNECTED
    assert aw.aw.tick() is None


def test_frames_are_logged(aw):
    aw.aw.handle_frame({"t": "batalha", "ev": [{"k": "morte", "quem": "jogador", "nome": "Charizard"},
                                               {"k": "troca", "id": WEAK, "nome": "Rattata"},
                                               {"k": "morte", "quem": "selvagem", "nome": "Pidgey"}]})
    texts = [e["text"] for e in aw.aw.events]
    assert any("Charizard" in t and "desmaiou" in t for t in texts)
    assert any("Rattata" in t for t in texts)
    assert not any("Pidgey" in t for t in texts)


def test_revive_mode_without_any_revive_left_goes_to_center_at_once(aw):
    _mode(aw, "revive")
    aw.conn.estado["items"] = {"205": 0, "206": 0}
    _kill(aw)
    assert aw.aw.tick() == "go_center"
