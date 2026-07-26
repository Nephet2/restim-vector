import json
from pathlib import Path

import pytest

from restim_vector.app import ControlPanelServer


class Request:
    def __init__(self, payload=None):
        self.payload = payload or {}

    async def json(self):
        return self.payload


def make_server(tmp_path: Path, script_path: Path):
    server = ControlPanelServer.__new__(ControlPanelServer)
    server.session_hub = type(
        "Hub",
        (),
        {"session": type("Session", (), {"funscript_path": str(script_path)})()},
    )()
    server.howl_source_mode = "generator"
    server.howl_active_activity = "flow"
    server.active_hwl_record_id = ""
    server.howl_active_score = {}
    server.howl_score_resume = {}
    server.howl_transition_log = []
    server.howl_commissioning_log = []
    server.state = type("State", (), {"last_event": ""})()
    server._howl_commissioning_path = lambda: tmp_path / "howl_commissioning.jsonl"
    return server


@pytest.mark.asyncio
async def test_funscript_load_aligns_to_authoritative_clock_before_completion(tmp_path):
    script = tmp_path / "video-linked.funscript"
    script.write_text(
        json.dumps({"actions": [{"at": 0, "pos": 0}, {"at": 1800000, "pos": 100}]}),
        encoding="utf-8",
    )
    server = make_server(tmp_path, script)
    server._authoritative_clock_for_funscript_load = lambda duration: {
        "clock_source": "mpc-hc-server",
        "clock_age_ms": 25.0,
        "player_state": "playing",
        "requested_position_seconds": 1691.0,
        "applied_position_seconds": 1691.0,
        "clamped": False,
        "duration_seconds": duration,
    }
    calls = []

    async def howl_request(command, payload=None, **kwargs):
        calls.append((command, payload or {}))
        if command == "status":
            return {"player": {"playing": False, "position": 0.0}}
        if command == "seek":
            return {"player": {"playing": True, "position": payload["position"]}}
        return {"player": {"playing": bool((payload or {}).get("play")), "position": 0.0}}

    server._howl_request = howl_request
    response = await server.howl_funscript_load(Request({"loop": False}))
    data = json.loads(response.text)

    assert data["ok"] is True
    assert [item[0] for item in calls] == ["status", "load_funscript", "seek"]
    assert calls[1][1]["position"] == pytest.approx(1691.0)
    assert calls[1][1]["play"] is True
    assert calls[2][1]["position"] == pytest.approx(1691.0)
    alignment = data["metadata"]["clock_alignment"]
    assert alignment["requested_position_seconds"] == pytest.approx(1691.0)
    assert alignment["confirmed_position_seconds"] == pytest.approx(1691.0)
    row = json.loads((tmp_path / "howl_commissioning.jsonl").read_text(encoding="utf-8").strip())
    assert row["clock_source"] == "mpc-hc-server"
    assert row["confirmed_position_seconds"] == pytest.approx(1691.0)


@pytest.mark.asyncio
async def test_funscript_load_clamps_authoritative_position_to_script_end(tmp_path):
    script = tmp_path / "short.funscript"
    script.write_text(
        json.dumps({"actions": [{"at": 0, "pos": 0}, {"at": 10000, "pos": 100}]}),
        encoding="utf-8",
    )
    server = make_server(tmp_path, script)
    server._authoritative_clock_for_funscript_load = lambda duration: {
        "clock_source": "mpc-hc-server",
        "clock_age_ms": 10.0,
        "player_state": "paused",
        "requested_position_seconds": 25.0,
        "applied_position_seconds": duration,
        "clamped": True,
        "duration_seconds": duration,
    }
    calls = []

    async def howl_request(command, payload=None, **kwargs):
        calls.append((command, payload or {}))
        if command == "status":
            return {"player": {"playing": True, "position": 5.0}}
        if command == "seek":
            return {"player": {"playing": False, "position": payload["position"]}}
        return {"player": {"playing": False, "position": 0.0}}

    server._howl_request = howl_request
    response = await server.howl_funscript_load(Request())
    data = json.loads(response.text)

    assert calls[1][1]["play"] is False
    assert calls[2][1]["position"] == pytest.approx(10.0)
    assert data["metadata"]["clock_alignment"]["clamped"] is True
    assert "clamped" in data["metadata"]["clock_alignment"]["warning"].lower()
