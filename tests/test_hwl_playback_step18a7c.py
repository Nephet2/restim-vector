import base64
import struct
from pathlib import Path

import pytest

from restim_vector.app import ControlPanelServer, HOWL_ADAPTER_HTML
from restim_vector.hwl_library import HwlLibraryIndex


class Request:
    def __init__(self, payload):
        self.payload = payload

    async def json(self):
        return self.payload


def make_hwl(path: Path, frames: int = 80):
    values = []
    for i in range(frames):
        x = i / max(1, frames - 1)
        values.extend((x, 1 - x, 0.3, 0.7))
    path.write_bytes(b"YEAHBOI!" + struct.pack(f"<{len(values)}f", *values))


@pytest.mark.asyncio
async def test_indexed_hwl_loads_to_documented_howl_endpoint_paused(tmp_path):
    root = tmp_path / "library"
    root.mkdir()
    file_path = root / "sample.hwl"
    make_hwl(file_path)
    library = HwlLibraryIndex(tmp_path / "index.json")
    library.add_root(str(root))
    library.scan()
    record_id = next(iter(library.records))
    library.analyse(record_id)

    server = ControlPanelServer.__new__(ControlPanelServer)
    server.hwl_library = library
    server.active_hwl_record_id = ""
    calls = []

    async def fake_howl(endpoint, payload=None, **_kwargs):
        calls.append((endpoint, payload))
        return {
            "options": {},
            "player": {"playing": False, "position": 0.0, "title": "sample.hwl", "duration": 2.0},
        }

    server._howl_request = fake_howl
    response = await server.howl_hwl_load(Request({"record_id": record_id, "loop": True}))
    assert response.status == 200
    assert calls[0][0] == "status"
    assert calls[1][0] == "load_hwl"
    assert calls[1][1]["play"] is False
    assert calls[1][1]["loop"] is True
    assert base64.b64decode(calls[1][1]["hwl"]) == file_path.read_bytes()
    assert server.active_hwl_record_id == record_id


@pytest.mark.asyncio
async def test_excluded_hwl_remains_available_for_manual_load(tmp_path):
    root = tmp_path / "library"
    root.mkdir()
    make_hwl(root / "excluded.hwl")
    library = HwlLibraryIndex(tmp_path / "index.json")
    library.add_root(str(root))
    library.scan()
    record_id = next(iter(library.records))
    library.update_flags(record_id, excluded=True)

    server = ControlPanelServer.__new__(ControlPanelServer)
    server.hwl_library = library
    server.active_hwl_record_id = ""
    async def fake_howl(endpoint, payload=None, **_kwargs):
        return {"options": {}, "player": {"playing": False, "position": 0.0, "title": "excluded.hwl", "duration": 2.0}}
    server._howl_request = fake_howl
    response = await server.howl_hwl_load(Request({"record_id": record_id}))
    assert response.status == 200


def test_howl_page_exposes_paused_load_and_live_map_clock():
    assert "Howl Adapter · Step 18A7C" in HOWL_ADAPTER_HTML
    assert "data-hwl-select" in HOWL_ADAPTER_HTML
    assert "loadCurrentHwl" in HOWL_ADAPTER_HTML
    assert "/api/howl/hwl/load" in HOWL_ADAPTER_HTML
    assert "Follow live Howl clock" in HOWL_ADAPTER_HTML
    assert "Load preserves the current transport state" in HOWL_ADAPTER_HTML
