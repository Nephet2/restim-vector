import json
from pathlib import Path

from restim_vector.session_hub import SessionHub, analyse_funscript


def test_funscript_analysis(tmp_path):
    script = tmp_path / "sample.funscript"
    script.write_text(json.dumps({"actions": [{"at": 0, "pos": 10}, {"at": 12500, "pos": 90}]}), encoding="utf-8")
    result = analyse_funscript(str(script))
    assert result["valid"] is True
    assert result["action_count"] == 2
    assert result["duration_seconds"] == 12.5


def test_settings_and_session_are_separate(tmp_path, monkeypatch):
    monkeypatch.setenv("APPDATA", str(tmp_path))
    hub = SessionHub()
    app = tmp_path / "mpc-hc.exe"
    app.write_text("", encoding="utf-8")
    media = tmp_path / "media.mp4"
    media.write_text("", encoding="utf-8")
    script = tmp_path / "media.funscript"
    script.write_text(json.dumps({"actions": [{"at": 1000, "pos": 50}]}), encoding="utf-8")
    sessions = tmp_path / "sessions"
    hub.update_settings({"mpc_hc": str(app), "sessions_folder": str(sessions)})
    hub.update_session({"name": "Test Session", "media_path": str(media), "funscript_path": str(script)})
    saved = hub.save_named_session()
    settings = json.loads(hub.settings_path.read_text(encoding="utf-8"))
    package = json.loads(saved.read_text(encoding="utf-8"))
    assert settings["mpc_hc"] == str(app)
    assert "mpc_hc" not in package
    assert package["media_path"] == str(media)


def test_readiness_requires_all_apps_media_and_valid_script(tmp_path, monkeypatch):
    monkeypatch.setenv("APPDATA", str(tmp_path))
    hub = SessionHub()
    apps = {}
    for key in ("mpc_hc", "multifunplayer", "restim", "vector_launcher"):
        p = tmp_path / f"{key}.exe"
        p.write_text("", encoding="utf-8")
        apps[key] = str(p)
    media = tmp_path / "x.mp4"
    media.write_text("", encoding="utf-8")
    script = tmp_path / "x.funscript"
    script.write_text(json.dumps({"actions": [{"at": 5000, "pos": 50}]}), encoding="utf-8")
    hub.update_settings(apps)
    hub.update_session({"media_path": str(media), "funscript_path": str(script)})
    assert hub.readiness()["ready"] is True


def test_session_hub_route_and_navigation_present():
    app_source = Path(__file__).parents[1] / "src" / "restim_vector" / "app.py"
    source = app_source.read_text(encoding="utf-8")
    assert 'app.router.add_get("/session-hub"' in source
    from restim_vector.session_hub import SESSION_HUB_HTML
    assert "Session Hub" in SESSION_HUB_HTML
    assert 'href="/session-hub"' in SESSION_HUB_HTML
