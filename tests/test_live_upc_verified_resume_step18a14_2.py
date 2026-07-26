import json
from pathlib import Path
from types import SimpleNamespace

import pytest

from restim_vector.app import ControlPanelServer, HOWL_ADAPTER_HTML


def _write_funscript(path: Path) -> None:
    path.write_text(json.dumps({"actions": [{"at": 0, "pos": 10}, {"at": 120000, "pos": 90}]}), encoding="utf-8")


def test_upc_reads_get_endpoints_with_diagnostic_json_decoder():
    assert "async function getApi(path)" in HOWL_ADAPTER_HTML
    assert "getApi('/api/howl/performance-state')" in HOWL_ADAPTER_HTML
    assert "getApi('/api/howl/conductor-state')" in HOWL_ADAPTER_HTML
    assert "returned non-JSON" in HOWL_ADAPTER_HTML


@pytest.mark.asyncio
async def test_play_after_stop_rejoins_authoritative_clock(tmp_path):
    script = tmp_path / "session.funscript"
    _write_funscript(script)
    server = ControlPanelServer.__new__(ControlPanelServer)
    server.session_hub = SimpleNamespace(session=SimpleNamespace(funscript_path=str(script)))
    server.howl_source_mode = "score"
    server.howl_active_score = {"source_type": "funscript", "path": str(script), "title": "session", "loop": False}
    server.howl_score_resume = {}
    server.howl_transition_log = []
    server._authoritative_clock_for_funscript_load = lambda duration: {
        "clock_source": "mpc-hc-server",
        "clock_age_ms": 12.0,
        "requested_position_seconds": 61.5,
        "applied_position_seconds": 61.5,
        "player_state": "playing",
        "clamped": False,
    }
    calls = []

    async def howl_request(command, payload):
        calls.append((command, payload))
        if command == "seek":
            return {"player": {"position": 61.5, "playing": False}}
        return {"player": {"position": 61.5, "playing": True}}

    server._howl_request = howl_request
    server._record_howl_transition = lambda event: dict(event, event_id="test")

    response = await server.howl_player_start(None)
    payload = json.loads(response.text)

    assert response.status == 200
    assert calls == [("seek", {"position": 61.5}), ("start_player", {})]
    assert payload["alignment"]["required"] is True
    assert server.howl_score_resume["position"] == 61.5
    assert server.howl_score_resume["playing"] is True
