import asyncio
import json
from pathlib import Path
from types import SimpleNamespace

import pytest

from restim_vector.app import ControlPanelServer, HOWL_ADAPTER_HTML


def _write_funscript(path: Path) -> None:
    path.write_text(json.dumps({"actions": [{"at": 0, "pos": 10}, {"at": 120000, "pos": 90}]}), encoding="utf-8")


@pytest.mark.asyncio
async def test_hard_neutral_resume_reseeks_active_funscript_before_release(tmp_path):
    script = tmp_path / "session.funscript"
    _write_funscript(script)
    server = ControlPanelServer.__new__(ControlPanelServer)
    server.state = SimpleNamespace(neutral_latched=True, last_event="", public_dict=lambda: {"neutral_latched": server.state.neutral_latched})
    server.session_hub = SimpleNamespace(session=SimpleNamespace(funscript_path=str(script)))
    server.howl_source_mode = "score"
    server.howl_active_score = {"source_type": "funscript", "path": str(script), "title": "session", "loop": False}
    server.howl_score_resume = {}
    server.howl_transition_log = []
    server.reporter = None
    server.log_queue = asyncio.Queue()
    calls = []

    server._authoritative_clock_for_funscript_load = lambda duration: {
        "clock_source": "mpc-hc-server",
        "clock_age_ms": 10.0,
        "requested_position_seconds": 57.2,
        "applied_position_seconds": 57.2,
        "player_state": "playing",
        "clamped": False,
    }

    async def howl_request(command, payload):
        calls.append((command, payload))
        if command == "seek":
            return {"player": {"position": 57.2, "playing": False}}
        return {"player": {"position": 57.2, "playing": command == "start_player"}}

    server._howl_request = howl_request
    server._record_howl_transition = lambda event: dict(event, event_id="test")

    response = await server.resume(None)
    payload = json.loads(response.text)

    assert response.status == 200
    assert calls == [("stop_player", {}), ("seek", {"position": 57.2}), ("start_player", {})]
    assert server.state.neutral_latched is False
    assert payload["howl_resume_alignment"]["required"] is True
    assert server.howl_score_resume["position"] == 57.2
    assert server.howl_score_resume["playing"] is True


@pytest.mark.asyncio
async def test_resume_stays_neutral_when_funscript_alignment_cannot_be_confirmed(tmp_path):
    script = tmp_path / "session.funscript"
    _write_funscript(script)
    server = ControlPanelServer.__new__(ControlPanelServer)
    server.state = SimpleNamespace(neutral_latched=True, last_event="", public_dict=lambda: {"neutral_latched": server.state.neutral_latched})
    server.session_hub = SimpleNamespace(session=SimpleNamespace(funscript_path=str(script)))
    server.howl_source_mode = "score"
    server.howl_active_score = {"source_type": "funscript", "path": str(script), "title": "session"}
    server.howl_score_resume = {}
    server.reporter = None
    server.log_queue = asyncio.Queue()
    server._authoritative_clock_for_funscript_load = lambda duration: None

    response = await server.resume(None)
    payload = json.loads(response.text)

    assert response.status == 409
    assert server.state.neutral_latched is True
    assert payload["ok"] is False
    assert "authoritative session clock" in payload["detail"]


def test_upc_panel_refreshes_continuously_and_immediately_after_funscript_load():
    assert "setInterval(refreshPerformanceSnapshot,1000)" in HOWL_ADAPTER_HTML
    assert "await loadHowlScenes();}catch(e)" in HOWL_ADAPTER_HTML
    assert "async function renderPerformanceSnapshot" in HOWL_ADAPTER_HTML
    assert "Howl local" in HOWL_ADAPTER_HTML
