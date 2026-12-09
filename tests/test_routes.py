from routes import RouteDecision, decide

STEPS = [
    {"id": 1, "level": 100, "slug": "onix", "done": False},
    {"id": 2, "level": 142, "slug": "pupitar", "done": False},
    {"id": 3, "level": 160, "slug": "tyranitar", "done": False},
]
HL = {"onix": 30, "pupitar": 120, "tyranitar": 200}


def test_none_below_first_level():
    assert decide(STEPS, 99, 300, HL).action == "none"


def test_switch_at_level():
    d = decide(STEPS, 100, 300, HL)
    assert (d.action, d.slug, d.step_id, d.skipped) == ("switch", "onix", 1, ())


def test_jump_goes_to_highest_and_skips_earlier():
    d = decide(STEPS, 150, 300, HL)
    assert (d.action, d.slug, d.step_id, d.skipped) == ("switch", "pupitar", 2, (1,))


def test_done_steps_ignored():
    steps = [{**STEPS[0], "done": True}, *STEPS[1:]]
    assert decide(steps, 100, 300, HL).action == "none"


def test_blocked_by_trainer_level():
    d = decide(STEPS, 170, 150, HL)
    assert d.action == "blocked" and d.step_id == 3 and "200" in d.reason


def test_blocked_unknown_slug():
    d = decide(STEPS, 100, 300, {"pupitar": 120})
    assert d.action == "blocked" and d.step_id == 1


def test_unknown_pokemon_level_is_none():
    assert decide(STEPS, None, 300, HL) == RouteDecision(action="none")


# ---------------------------------------------------------------- RouteRunner
import asyncio  # noqa: E402

import pytest  # noqa: E402

from config import build_account_config  # noqa: E402
from connection import AccountConnection, State  # noqa: E402
from hunt import HuntSession  # noqa: E402
from manager import AccountManager  # noqa: E402
from notify import DailyStats, Notifier  # noqa: E402
from routes import RouteRunner  # noqa: E402


class _Notes:
    def __init__(self):
        self.sent = []

    def send(self, title, description="", *a, **k):
        self.sent.append((title, description))


class _Rig:
    pass


@pytest.fixture
def rig(store, tmp_path, monkeypatch):
    mgr = AccountManager(store, Notifier(""), DailyStats(path=str(tmp_path / "d.json")))

    def fake_spawn(self, row):
        conn = AccountConnection(build_account_config(row), self.settings(), self.notifier, self.daily)
        self._conns[conn.acc.index] = conn

    monkeypatch.setattr(AccountManager, "_spawn", fake_spawn)
    r = _Rig()
    r.acc_id = mgr.add({"nick": "Ash", "token": "tok_" + "z" * 30, "device_id": "dev-12345678"})
    r.conn = conn = mgr.get(r.acc_id)
    conn.state = State.ONLINE
    conn.hunt._ws = object()
    conn.estado.update({"level": 300, "huntSlug": "onix", "activeId": 1,
                        "pokemons": [{"id": 1, "level": 100}]})
    conn.hunts.extend([{"slug": "onix", "nivel": 30}, {"slug": "pupitar", "nivel": 120}])
    conn.hunt.session = HuntSession(slug="onix")
    r.calls = []

    def spy(slug):
        r.calls.append(slug)
        conn.pending_hunt = slug

    conn.queue_hunt = spy
    r.notes = conn.notifier = _Notes()
    r.t = [0.0]
    r.store = store
    r.runner = RouteRunner(conn, store, clock=lambda: r.t[0], confirm_timeout_s=60.0)
    r.enable = lambda steps: (store.set_route(r.acc_id, steps), store.set_flag(f"route_enabled:{r.acc_id}", True))
    r.step = lambda: asyncio.run(r.runner.step_once())
    return r


def test_runner_disabled_does_nothing(rig):
    rig.store.set_route(rig.acc_id, [{"level": 100, "slug": "pupitar"}])
    rig.step()
    assert rig.calls == []


def test_runner_queues_hunt_when_level_reached(rig):
    rig.enable([{"level": 100, "slug": "pupitar"}])
    rig.step()
    assert rig.calls == ["pupitar"]


def test_runner_marks_done_after_confirmation(rig):
    rig.enable([{"level": 100, "slug": "pupitar"}])
    rig.step()
    rig.conn.hunt.session = HuntSession(slug="pupitar")
    rig.conn.pending_hunt = None
    rig.step()
    assert rig.store.list_route(rig.acc_id)[0]["done"] is True
    rig.step()
    assert rig.calls == ["pupitar"]


def test_runner_already_on_target_marks_done_without_sending(rig):
    rig.conn.hunt.session = HuntSession(slug="pupitar")
    rig.enable([{"level": 100, "slug": "pupitar"}])
    rig.step()
    assert rig.calls == []
    assert rig.store.list_route(rig.acc_id)[0]["done"] is True


def test_runner_offline_does_nothing(rig):
    rig.enable([{"level": 100, "slug": "pupitar"}])
    rig.conn.state = State.DISCONNECTED
    rig.step()
    assert rig.calls == []


def test_runner_unknown_active_pokemon_does_nothing(rig):
    rig.enable([{"level": 100, "slug": "pupitar"}])
    rig.conn.estado["activeId"] = None
    rig.step()
    assert rig.calls == []
    assert rig.runner.status()["next"] == {"level": 100, "slug": "pupitar", "remaining": None}


def test_runner_retry_once_then_pause_and_notify(rig):
    rig.enable([{"level": 100, "slug": "pupitar"}])
    rig.step()
    rig.conn.pending_hunt = None          # o jogo ignorou e a fila desistiu
    rig.step()
    assert rig.calls == ["pupitar", "pupitar"]
    rig.conn.pending_hunt = None
    rig.step()
    assert rig.store.get_flag(f"route_enabled:{rig.acc_id}") is False
    assert len(rig.notes.sent) == 1
    rig.step()
    assert [c for c in rig.calls if c] == ["pupitar", "pupitar"]   # pausada: nenhum envio novo (o None é o cancelamento da fila)


def test_runner_timeout_counts_as_failure(rig):
    rig.enable([{"level": 100, "slug": "pupitar"}])
    rig.step()
    rig.t[0] = 61.0                        # fila ainda pendente, mas passou o tempo
    rig.step()
    assert rig.calls == ["pupitar", "pupitar"]


def test_runner_blocked_notifies_once(rig):
    rig.conn.hunts[1]["nivel"] = 400      # pupitar exige nível 400; a conta está no 300
    rig.enable([{"level": 100, "slug": "pupitar"}])
    rig.step()
    rig.step()
    assert rig.calls == [] and len(rig.notes.sent) == 1
    assert "400" in rig.runner.status()["blocked"]
    rig.conn.estado["level"] = 450         # a conta subiu: agora pode trocar
    rig.step()
    assert rig.calls == ["pupitar"] and rig.runner.status()["blocked"] is None


def test_runner_status_next_and_remaining(rig):
    rig.conn.estado["pokemons"][0]["level"] = 90
    rig.enable([{"level": 100, "slug": "pupitar"}])
    assert rig.runner.status() == {"enabled": True, "blocked": None,
                                   "next": {"level": 100, "slug": "pupitar", "remaining": 10}}
