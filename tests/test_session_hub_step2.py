from pathlib import Path

from restim_vector.app import ControlState, LatestState
from restim_vector.session_hub import SessionHub, SESSION_HUB_HTML


def test_operator_scaling_axes_enabled_by_default():
    state = ControlState()
    latest = LatestState()
    assert state.live_volume_enabled is True
    assert state.live_p0_enabled is True
    assert state.live_c0_enabled is True
    assert state.live_p1_enabled is True
    assert state.live_p3_enabled is True
    assert latest.volume_live is True
    assert latest.p0_live is True
    assert latest.c0_live is True
    assert latest.p1_live is True
    assert latest.p3_live is True


def test_session_hub_step2_launch_controls_present():
    assert "Launch session" in SESSION_HUB_HTML
    assert "/api/session-hub/launch" in (Path(__file__).parents[1] / "src" / "restim_vector" / "app.py").read_text(encoding="utf-8")


def test_launch_application_uses_selected_media(tmp_path, monkeypatch):
    monkeypatch.setenv("APPDATA", str(tmp_path))
    app = tmp_path / "mpc.exe"
    media = tmp_path / "movie.mp4"
    app.write_text("", encoding="utf-8")
    media.write_text("", encoding="utf-8")
    hub = SessionHub()
    hub.update_settings({"mpc_hc": str(app)})
    hub.update_session({"media_path": str(media)})
    captured = {}

    class Dummy:
        pid = 123
        def poll(self):
            return None

    def fake_launch(path_text, extra_args=None):
        captured["path"] = path_text
        captured["args"] = extra_args
        return Dummy()

    monkeypatch.setattr(hub, "_launch_command", fake_launch)
    result = hub.launch_application("mpc_hc", include_media=True)
    assert result["launched"] is True
    assert captured["args"] == [str(media)]
