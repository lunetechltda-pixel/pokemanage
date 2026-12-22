"""O bot.log não cresce para sempre e não se enche de linhas por bola nem de rastros de quedas passageiras."""
import asyncio
import logging
import os

import pytest

import desktop
import market
from balls import BallManager
from hunt import HuntManager
from market_sell import AutoSell
from tower_raid import TowerRaid


def read(path):
    with open(path, encoding="utf-8") as f:
        return f.read()


def test_the_log_rotates_and_keeps_only_one_old_copy(tmp_path):
    path = str(tmp_path / "bot.log")
    log = desktop.RotatingLog(path, max_bytes=100)
    for i in range(20):
        log.write(f"linha {i:02d} " + "x" * 20 + "\n")
    log.flush()
    assert os.path.getsize(path) <= 100 and os.path.getsize(path + ".1") <= 100
    assert "linha 19" in read(path)
    assert sorted(os.listdir(tmp_path)) == ["bot.log", "bot.log.1"]


def test_a_log_that_is_already_huge_is_set_aside_at_startup_not_erased(tmp_path):
    path = str(tmp_path / "bot.log")
    with open(path, "w", encoding="utf-8") as f:
        f.write("antigo\n" * 100)
    desktop.RotatingLog(path, max_bytes=100).write("novo\n")
    assert "antigo" in read(path + ".1") and read(path) == "novo\n"


def test_if_the_file_cannot_be_renamed_it_keeps_writing(tmp_path, monkeypatch):
    path = str(tmp_path / "bot.log")
    log = desktop.RotatingLog(path, max_bytes=20)

    def locked(*_):
        raise PermissionError("em uso")

    monkeypatch.setattr(os, "replace", locked)
    log.write("a" * 30 + "\n")
    log.write("depois\n")
    log.flush()
    assert "depois" in read(path)


def test_throws_and_kills_stay_out_of_the_normal_log(caplog):
    balls = BallManager.__new__(BallManager)
    balls.account_name, balls.allow, balls._pending, balls._corpses, balls._names = "t", None, set(), {}, {}
    balls._wake, balls.failed = asyncio.Event(), 0
    hunt = HuntManager("t", {}, [])
    hunt.on_welcome()
    with caplog.at_level(logging.INFO):
        balls.handle_frame({"t": "batalha", "ev": [{"k": "fugiu", "nome": "Larvitar", "level": 5},
                                                   {"k": "bola", "slot": 1, "sucesso": False, "ballId": 1}]})
        hunt.handle_frame({"t": "batalha", "ev": [{"k": "morte", "quem": "selvagem", "slot": 1, "nome": "Larvitar"}]})
    assert not [r for r in caplog.records if any(w in r.getMessage() for w in ("fugiu", "falhou", "morreu"))]


class Conn:
    class acc:
        index = 1


@pytest.mark.parametrize("cls", [AutoSell, TowerRaid])
@pytest.mark.parametrize("error", [market.MarketError("conta offline"), ConnectionError("sem conexão com o jogo"),
                                   RuntimeError("conta offline")])
def test_a_dropped_connection_is_one_warning_without_a_traceback(cls, error, caplog, monkeypatch):
    worker = cls.__new__(cls)
    worker.conn = Conn()

    async def fail():
        raise error

    async def stop(_):
        raise asyncio.CancelledError

    async def nothing():
        return None

    worker.run_once, worker.answer_choices, worker.adjust_lead, worker._boss_timeout = fail, nothing, nothing, nothing
    worker.entry_step = nothing
    monkeypatch.setattr(asyncio, "sleep", stop)
    with caplog.at_level(logging.INFO), pytest.raises(asyncio.CancelledError):
        asyncio.run(worker.run_forever())
    records = [r for r in caplog.records if r.name != "asyncio"]
    assert len(records) == 1 and records[0].levelno == logging.WARNING and records[0].exc_info is None


@pytest.mark.parametrize("cls", [AutoSell, TowerRaid])
def test_a_real_bug_still_leaves_the_traceback(cls, caplog, monkeypatch):
    worker = cls.__new__(cls)
    worker.conn = Conn()

    async def fail():
        raise KeyError("campo")

    async def stop(_):
        raise asyncio.CancelledError

    async def nothing():
        return None

    worker.run_once, worker.answer_choices, worker.adjust_lead, worker._boss_timeout = fail, nothing, nothing, nothing
    worker.entry_step = nothing
    monkeypatch.setattr(asyncio, "sleep", stop)
    with pytest.raises(asyncio.CancelledError):
        asyncio.run(worker.run_forever())
    assert caplog.records[-1].exc_info is not None
