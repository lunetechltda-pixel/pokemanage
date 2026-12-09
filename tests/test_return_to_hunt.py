import pytest

from return_to_hunt import ReturnToHunt
from test_routes import rig  # noqa: F401  (fixture: conexão online sem rede)


@pytest.fixture
def rth(rig):  # noqa: F811
    rig.store.set_flag(f"return_to_hunt:{rig.acc_id}", True)
    rig.conn.estado.update(huntSlug="onix", noCentro=False)
    rig.back = ReturnToHunt(rig.conn, rig.store, clock=lambda: rig.t[0], debounce_s=3.0)
    return rig


def _die(r, at):
    r.conn.estado["noCentro"] = True
    r.t[0] = at


def test_returns_to_last_hunt_after_debounce(rth):
    assert rth.back.tick() is None
    _die(rth, 10.0)
    assert rth.back.tick() is None          # acabou de ir ao Center
    rth.t[0] = 11.0
    assert rth.back.tick() is None          # ainda no tempo de espera
    rth.t[0] = 13.0
    assert rth.back.tick() == "onix"
    rth.t[0] = 20.0
    assert rth.back.tick() is None          # uma vez só por ida ao Center


def test_rearms_after_leaving_center(rth):
    rth.back.tick()
    _die(rth, 10.0); rth.back.tick()
    rth.t[0] = 14.0
    assert rth.back.tick() == "onix"
    rth.conn.estado["noCentro"] = False
    rth.back.tick()
    _die(rth, 30.0); rth.back.tick()
    rth.t[0] = 34.0
    assert rth.back.tick() == "onix"


def test_disabled_flag_returns_none(rth):
    rth.store.set_flag(f"return_to_hunt:{rth.acc_id}", False)
    rth.back.tick()
    _die(rth, 10.0); rth.back.tick()
    rth.t[0] = 20.0
    assert rth.back.tick() is None


def test_boss_fight_blocks(rth, monkeypatch):
    rth.back.tick()
    monkeypatch.setattr(type(rth.conn.boss), "busy", property(lambda s: True))
    _die(rth, 10.0); rth.back.tick()
    rth.t[0] = 20.0
    assert rth.back.tick() is None


def test_boss_arena_active_blocks(rth, monkeypatch):
    rth.back.tick()
    monkeypatch.setattr(type(rth.conn.boss), "active", lambda s: True)
    _die(rth, 10.0); rth.back.tick()
    rth.t[0] = 20.0
    assert rth.back.tick() is None


def test_pending_route_switch_not_overridden(rth):
    rth.back.tick()
    rth.conn.pending_hunt = "pupitar"
    _die(rth, 10.0); rth.back.tick()
    rth.t[0] = 20.0
    assert rth.back.tick() is None


def test_offline_returns_none(rth):
    from connection import State
    rth.back.tick()
    _die(rth, 10.0); rth.back.tick()
    rth.conn.state = State.DISCONNECTED
    rth.t[0] = 20.0
    assert rth.back.tick() is None


def test_never_seen_a_hunt_returns_none(rth):
    rth.conn.estado["huntSlug"] = None
    _die(rth, 10.0); rth.back.tick()
    rth.t[0] = 20.0
    assert rth.back.tick() is None
