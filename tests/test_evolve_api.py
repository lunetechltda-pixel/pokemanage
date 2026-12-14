from test_actions_api import H, env  # noqa: F401


def test_requires_login(env):  # noqa: F811
    c, _, acc_id, _ = env
    assert c.get(f"/api/accounts/{acc_id}/evolve").status_code == 401


def test_default_off_then_configure(env):  # noqa: F811
    c, conn, acc_id, _ = env
    conn.autoevo = __import__("auto_evolve").AutoEvolve(conn, env[3])
    assert c.get(f"/api/accounts/{acc_id}/evolve", headers=H).json()["on"] is False
    r = c.put(f"/api/accounts/{acc_id}/evolve", json={"on": True, "minPotency": 4, "includeTeam": True}, headers=H).json()
    assert r["ok"] and r["on"] and r["minPotency"] == 4 and r["includeTeam"]
    assert r["log"][-1]["text"].startswith("Auto-evolução ligada")


def test_rejects_bad_potency_and_unknown_account(env):  # noqa: F811
    c, conn, acc_id, _ = env
    conn.autoevo = __import__("auto_evolve").AutoEvolve(conn, env[3])
    assert c.put(f"/api/accounts/{acc_id}/evolve", json={"on": True, "minPotency": 9}, headers=H).status_code == 422
    assert c.get("/api/accounts/999/evolve", headers=H).status_code == 404


def test_stone_buying_is_saved_and_needs_a_cap(env):  # noqa: F811
    c, conn, acc_id, _ = env
    conn.autoevo = __import__("auto_evolve").AutoEvolve(conn, env[3])
    url = f"/api/accounts/{acc_id}/evolve"
    r = c.put(url, json={"on": True, "buyStones": True, "maxStonePrice": 900}, headers=H).json()
    assert r["buyStones"] is True and r["maxStonePrice"] == 900
    r = c.put(url, json={"on": True}, headers=H).json()          # corpo antigo não desliga a compra
    assert r["buyStones"] is True and r["maxStonePrice"] == 900
    assert c.put(url, json={"on": True, "buyStones": True, "maxStonePrice": 0}, headers=H).status_code == 400
