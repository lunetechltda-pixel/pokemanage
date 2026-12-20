"""Rotas dos perfis de atividades."""
import activity_profiles as ap
from test_actions_api import H, env  # noqa: F401  (fixture: 1 conta online com FakeWS, sem rede)


def body(**tower):
    data = ap.default_data()
    data["tower"].update(on=True, **tower)
    data["raid"]["on"] = True
    return {"name": "Diárias", "data": data}


def test_requires_login(env):  # noqa: F811
    c, *_ = env
    assert c.get("/api/activities/profiles").status_code == 401
    assert c.post("/api/activities/profiles", json=body()).status_code == 401


def test_create_list_apply_and_delete(env):  # noqa: F811
    c, conn, acc_id, store = env
    pid = c.post("/api/activities/profiles", json=body(target=30), headers=H).json()["profile"]["id"]
    got = c.get("/api/activities/profiles", headers=H).json()
    assert got["profiles"][0]["name"] == "Diárias" and got["profiles"][0]["summary"] == "Raid semanal"
    assert got["default"]["boss"]["on"] is False and got["targets"][0] == 10

    assert c.post(f"/api/accounts/{acc_id}/activity-profile", json={"profileId": pid}, headers=H).json()["ok"]
    assert c.get("/api/activities/profiles", headers=H).json()["active"] == {f"acc{acc_id}": pid}

    assert c.delete(f"/api/activities/profiles/{pid}", headers=H).json()["ok"]
    assert c.get("/api/activities/profiles", headers=H).json()["profiles"] == []


def test_a_bad_value_comes_back_with_the_explanation(env):  # noqa: F811
    c, *_ = env
    r = c.post("/api/activities/profiles", json=body(target=15), headers=H)
    assert r.status_code == 400 and "andar" in r.json()["error"].lower()


def test_lists_the_bosses_the_accounts_can_fight(env):  # noqa: F811
    c, conn, *_ = env
    conn.boss_catalog = [{"key": "zapdos", "name": "Zapdos", "level": 100}]
    conn.boss_playable = [{"key": "zapdos", "minNivelTreinador": 100}]
    assert c.get("/api/activities/profiles", headers=H).json()["bosses"] == [
        {"key": "zapdos", "name": "Zapdos", "level": 100}]


def test_each_account_edits_its_own_tower_and_top_catch_and_a_clash_is_refused(env):  # noqa: F811
    from tower_raid import TowerRaid
    from top_catch import TopCatch

    c, conn, acc_id, store = env
    conn.towerraid = getattr(conn, "towerraid", None) or TowerRaid(conn, store)
    conn.topcatch = getattr(conn, "topcatch", None) or TopCatch(conn, store)
    base = f"/api/accounts/{acc_id}"
    assert c.put(f"{base}/tower-raid", json={"tower": True, "hour": 18, "minute": 0}, headers=H).status_code == 200
    top = {"on": True, "species": ["Rattata"], "start": "10:00", "end": "11:00", "durMin": 10, "durMax": 20}
    r = c.put(f"{base}/top-catch", json={**top, "lixo": 1}, headers=H)
    assert r.status_code == 200 and r.json()["on"] is True and r.json()["start"] == "10:00"
    r = c.put(f"{base}/top-catch", json={"start": "17:50", "end": "18:10"}, headers=H)
    assert r.status_code == 400 and "Torre" in r.json()["error"]
    r = c.put(f"{base}/tower-raid", json={"hour": 10}, headers=H)                 # a Torre em cima do Top Catch também
    assert r.status_code == 400 and conn.towerraid.config()["hour"] == 18
    assert c.put(f"{base}/top-catch", json={"on": False}).status_code == 401
