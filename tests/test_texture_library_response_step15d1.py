import asyncio
import json

from restim_vector.app import (
    ControlPanelServer,
    ControlState,
    CONTROL_PANEL_HTML,
    VR_PERFORMANCE_HTML,
)


class _DummyResponse:
    pass


def _server():
    class _Queue:
        async def put(self, _value):
            return None

    return ControlPanelServer(
        ControlState(), None, None, None, _Queue(), "127.0.0.1", 0
    )


def test_texture_library_routes_are_registered_in_server_source():
    import inspect

    source = inspect.getsource(ControlPanelServer.start)
    assert 'add_get("/api/texture-library", self.texture_library_get)' in source
    assert 'add_post("/api/texture-library/apply", self.texture_library_apply)' in source
    assert 'add_post("/api/texture-library/save", self.texture_library_save)' in source
    assert 'add_post("/api/texture-library/delete", self.texture_library_delete)' in source


def test_texture_library_get_returns_one_valid_json_document():
    response = asyncio.run(_server().texture_library_get(_DummyResponse()))
    payload = response.body.decode("utf-8")
    parsed = json.loads(payload)
    assert parsed["active"] == "baseline"
    assert "baseline" in parsed["items"]
    assert payload.lstrip().startswith("{")
    assert payload.rstrip().endswith("}")


def test_large_control_page_does_not_claim_vr_connectivity_failure():
    assert "VR status unavailable" not in VR_PERFORMANCE_HTML
    assert "Control data unavailable" in VR_PERFORMANCE_HTML
    assert "Texture Library data unavailable" in CONTROL_PANEL_HTML
