import json
from pathlib import Path
import pytest
from restim_vector.app import ControlPanelServer, HOWL_ADAPTER_HTML

class Request:
    def __init__(self, payload): self.payload = payload
    async def json(self): return self.payload

def test_unified_load_labels_and_log_controls_are_visible():
    assert 'Load Vector funscript' in HOWL_ADAPTER_HTML
    assert 'Load preserves the current transport state' in HOWL_ADAPTER_HTML
    assert 'Open log folder' in HOWL_ADAPTER_HTML
    assert 'Switch live' not in HOWL_ADAPTER_HTML

@pytest.mark.asyncio
async def test_commissioning_write_returns_confirmed_path(tmp_path, monkeypatch):
    server = ControlPanelServer.__new__(ControlPanelServer)
    server.howl_transition_log = [{"at": 1.0, "from_mode": "score", "to_mode": "generator"}]
    server.howl_commissioning_log = []
    monkeypatch.setattr(server, '_howl_commissioning_path', lambda: tmp_path / 'howl_commissioning.jsonl')
    response = await server.howl_commissioning_add(Request({"result": "no_gap", "notes": "instant"}))
    payload = json.loads(response.text)
    assert payload['ok'] is True
    assert payload['log_path'] == str(tmp_path / 'howl_commissioning.jsonl')
    assert Path(payload['log_path']).exists()
    row = json.loads(Path(payload['log_path']).read_text().strip())
    assert row['result'] == 'no_gap'
