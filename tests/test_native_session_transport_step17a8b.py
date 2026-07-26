import asyncio
import json
from pathlib import Path

from restim_vector.app import CONTROL_PANEL_HTML, ControlState, NativeFunscriptPlayer
from restim_vector.session_hub import SessionHub, SessionPackage, validate_session_definition


def make_script(tmp_path: Path) -> Path:
    path = tmp_path / "sample.funscript"
    path.write_text(json.dumps({"actions": [
        {"at": 0, "pos": 0}, {"at": 1000, "pos": 100}, {"at": 2000, "pos": 0}
    ]}), encoding="utf-8")
    return path


def test_script_hub_is_default_source():
    assert ControlState().input_source == "native"
    assert SessionPackage().preferred_source == "Script Hub"
    assert SessionPackage().launch_multifunplayer is False
    assert validate_session_definition(SessionPackage())["valid"]


def test_internal_transport_plays_without_video(tmp_path):
    player = NativeFunscriptPlayer()
    player.load(str(make_script(tmp_path)))
    player.set_clock_mode("internal", 10.0)
    player.play(10.0)
    assert player.update(10.5, player.path) == 0.5
    assert player.internal_running
    player.pause(10.5)
    assert player.update(11.5, player.path) == 0.5
    player.seek(1.5, 11.5)
    assert player.update(11.5, player.path) == 0.5


def test_internal_transport_rate_and_end(tmp_path):
    player = NativeFunscriptPlayer()
    player.load(str(make_script(tmp_path)))
    player.set_clock_mode("internal", 0.0)
    player.set_rate(2.0, 0.0)
    player.play(0.0)
    player.update(1.1, player.path)
    assert player.position_s == 2.0
    assert player.player_state == "ended"
    assert not player.internal_running


def test_step17a8b_controls_are_visible():
    for text in ("Native Session Transport Step 17A8B", "Script Hub transport", "Internal · no video", "/api/native-transport"):
        assert text in CONTROL_PANEL_HTML


def test_session_hub_does_not_require_mfp_or_media_for_internal_mode(tmp_path, monkeypatch):
    monkeypatch.setenv("APPDATA", str(tmp_path / "appdata"))
    hub = SessionHub()
    script = make_script(tmp_path)
    restim = tmp_path / "restim.exe"
    restim.write_bytes(b"")
    hub.settings.restim = str(restim)
    hub.settings.mpc_hc = ""
    hub.settings.multifunplayer = ""
    hub.session.funscript_path = str(script)
    hub.session.media_path = ""
    hub.session.launch_multifunplayer = False
    readiness = hub.readiness()
    assert readiness["ready"]
    assert readiness["duration_comparison"].startswith("No media selected")
