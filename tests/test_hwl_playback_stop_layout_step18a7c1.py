from restim_vector.app import HOWL_ADAPTER_HTML


def test_howl_page_has_conventional_stop_control():
    assert 'id="stop"' in HOWL_ADAPTER_HTML
    assert '/api/howl/player/reset' in HOWL_ADAPTER_HTML
    assert "stop and return to start" in HOWL_ADAPTER_HTML


def test_frequency_controls_are_width_safe():
    assert '.freq-row input{width:100%;min-width:0}' in HOWL_ADAPTER_HTML
    assert '.manual-grid>*{min-width:0}' in HOWL_ADAPTER_HTML
    assert '@media(max-width:1040px)' in HOWL_ADAPTER_HTML

import pytest
from restim_vector.app import ControlPanelServer


@pytest.mark.asyncio
async def test_stop_pauses_then_returns_to_zero():
    server = ControlPanelServer.__new__(ControlPanelServer)
    calls = []

    async def fake_howl(endpoint, payload=None, **_kwargs):
        calls.append((endpoint, payload))
        return {"options": {}, "player": {"playing": False, "position": 0.0}}

    server._howl_request = fake_howl
    response = await server.howl_player_reset(None)
    assert response.status == 200
    assert calls == [("stop_player", {}), ("seek", {"position": 0.0})]
