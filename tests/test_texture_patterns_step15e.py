import asyncio
import json

from restim_vector.app import (
    ControlPanelServer, ControlState, TEXTURE_PATTERN_FACTORY, VR_PERFORMANCE_HTML
)


class _Queue:
    async def put(self, _value):
        return None


def _server():
    return ControlPanelServer(ControlState(), None, None, None, _Queue(), "127.0.0.1", 0)


def test_factory_texture_patterns_use_known_texture_characters():
    known = {"baseline", "lighter", "smoother", "more_rumbly", "heavier", "sharper", "more_pronounced"}
    assert set(TEXTURE_PATTERN_FACTORY) == {"build", "breathe", "contrast", "sustain"}
    for pattern in TEXTURE_PATTERN_FACTORY.values():
        assert pattern["steps"]
        assert all(step["texture"] in known for step in pattern["steps"])


def test_texture_pattern_endpoint_returns_valid_json():
    response = asyncio.run(_server().texture_patterns(None))
    payload = json.loads(response.body.decode("utf-8"))
    assert "build" in payload["patterns"]
    assert payload["running"] is False


def test_vr_page_has_status_row_and_texture_pattern_tiles():
    assert 'id="vrMfpDot"' in VR_PERFORMANCE_HTML
    assert 'id="vrRestimDot"' in VR_PERFORMANCE_HTML
    assert 'id="vrReadyDot"' in VR_PERFORMANCE_HTML
    assert 'id="vrAiDot"' in VR_PERFORMANCE_HTML
    assert 'id="texturePatterns"' in VR_PERFORMANCE_HTML
    assert "/api/texture-patterns/start" in VR_PERFORMANCE_HTML
