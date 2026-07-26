import json
from pathlib import Path
import pytest

from restim_vector.app import ControlPanelServer, HOWL_ADAPTER_HTML


class Request:
    def __init__(self, payload=None): self.payload = payload or {}
    async def json(self): return self.payload


def make_server(tmp_path):
    server = ControlPanelServer.__new__(ControlPanelServer)
    server.howl_score_resume = {}
    server.howl_active_score = {}
    server.howl_source_mode = "generator"
    server.howl_active_activity = "flow"
    server.active_hwl_record_id = ""
    server.howl_transition_log = []
    server.howl_commissioning_log = []
    server.howl_scenes = []
    server.howl_scene_hold_task = None
    server.state = type("State", (), {"last_event": ""})()
    server.hwl_library = type("Library", (), {"records": {}})()
    server._howl_commissioning_path = lambda: tmp_path / "howl_commissioning.jsonl"
    return server


def test_return_target_is_visible_in_howl_page():
    assert 'returnScoreTarget' in HOWL_ADAPTER_HTML
    assert 'Return target:' in HOWL_ADAPTER_HTML


@pytest.mark.asyncio
async def test_return_to_funscript_restores_position_and_transport(tmp_path):
    path = tmp_path / "sample.funscript"
    path.write_text(json.dumps({"actions": [{"at": 0, "pos": 0}, {"at": 10000, "pos": 100}]}), encoding="utf-8")
    server = make_server(tmp_path)
    server.howl_score_resume = {"source_type": "funscript", "path": str(path), "title": "sample", "loop": False, "position": 4.5, "playing": True}
    calls = []
    async def request(command, payload=None, **kwargs):
        calls.append((command, payload or {}))
        return {"player": {"title": "sample", "playing": command == "start_player"}}
    server._howl_request = request
    response = await server.howl_return_to_score(Request())
    payload = json.loads(response.text)
    assert payload["ok"] is True
    assert payload["source_type"] == "funscript"
    assert [c[0] for c in calls] == ["load_funscript", "seek", "start_player"]
    assert calls[1][1]["position"] == 4.5
    assert server.howl_active_score["source_type"] == "funscript"
    assert (tmp_path / "howl_commissioning.jsonl").exists()


@pytest.mark.asyncio
async def test_return_to_hwl_restores_the_remembered_record(tmp_path):
    hwl = tmp_path / "score.hwl"
    hwl.write_bytes(b"YEAHBOI!" + b"\0" * 16)
    server = make_server(tmp_path)
    server.hwl_library.records = {"abc": {"present": True, "absolute_path": str(hwl)}}
    server.howl_score_resume = {"source_type": "hwl", "record_id": "abc", "title": "score.hwl", "loop": True, "position": 2.0, "playing": False}
    calls = []
    async def request(command, payload=None, **kwargs):
        calls.append((command, payload or {}))
        return {"player": {"title": "score.hwl", "playing": False}}
    server._howl_request = request
    response = await server.howl_return_to_score(Request())
    payload = json.loads(response.text)
    assert payload["source_type"] == "hwl"
    assert [c[0] for c in calls] == ["load_hwl", "seek"]
    assert server.active_hwl_record_id == "abc"


def test_transition_logging_creates_file_without_manual_rating(tmp_path):
    server = make_server(tmp_path)
    server._record_howl_transition({"from_mode": "score", "to_mode": "generator", "activity": "flow"})
    path = tmp_path / "howl_commissioning.jsonl"
    assert path.exists()
    row = json.loads(path.read_text(encoding="utf-8").strip())
    assert row["event_type"] == "transition"
    assert row["activity"] == "flow"
