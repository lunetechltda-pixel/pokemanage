"""Rotas dos perfis de atividades."""
import activity_profiles as ap
from test_actions_api import H, env  # noqa: F401  (fixture: 1 conta online com FakeWS, sem rede)


def body(**tower):
    data = ap.default_data()
    data["tower"].update(on=True, **tower)
    return {"name": "Diárias", "data": data}


def test_requires_login(env):  # noqa: F811
    c, *_ = env
    assert c.get("/api/activities/profiles").status_code == 401
    assert c.post("/api/activities/profiles", json=body()).status_code == 401


def test_create_list_apply_and_delete(env):  # noqa: F811
    c, conn, acc_id, store = env
    pid = c.post("/api/activities/profiles", json=body(target=30), headers=H).json()["profile"]["id"]
    got = c.get("/api/activities/profiles", headers=H).json()
    assert got["profiles"][0]["name"] == "Diárias" and "Torre até o 30" in got["profiles"][0]["summary"]
    assert got["default"]["boss"]["on"] is False and got["targets"][0] == 10

    assert c.post(f"/api/accounts/{acc_id}/activity-profile", json={"profileId": pid}, headers=H).json()["ok"]
    assert c.get("/api/activities/profiles", headers=H).json()["active"] == {f"acc{acc_id}": pid}

    assert c.put(f"/api/accounts/{acc_id}/tower-time", json={"hour": 22, "minute": 15}, headers=H).json()["ok"]
    assert c.get("/api/activities/profiles", headers=H).json()["times"][f"acc{acc_id}"] == {"hour": 22, "minute": 15}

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
