import desktop
import lancador


def test_reopens_the_app_after_an_update_and_stops_when_it_is_closed():
    codes = [75, 75, 0]
    envs = []

    def spawn(cmd, env, cwd):
        envs.append(env)
        assert cmd[-1].endswith("desktop.py")
        return codes.pop(0)

    assert lancador.run(spawn=spawn) == 0
    assert len(envs) == 3 and envs[0]["POKEIDLE_SUPERVISED"] == "1"


def test_the_window_keeps_its_preferences_between_restarts(tmp_path):
    opts = desktop.webview_options(str(tmp_path))
    assert opts["private_mode"] is False and opts["storage_path"].startswith(str(tmp_path))
