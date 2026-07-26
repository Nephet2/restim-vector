from types import SimpleNamespace

import pytest

from restim_vector import app
from restim_vector.session_hub import SessionHub


def make_server(platform: str):
    server = app.ControlPanelServer.__new__(app.ControlPanelServer)
    server.session_hub = SimpleNamespace(session=SimpleNamespace(platform=platform))
    return server


def test_howl_platform_maps_generic_volume_to_bounded_power():
    server = make_server("howl")
    action, actions = server._enforce_platform_capability_firewall("volume_down", None)
    assert action == "howl_power_down"
    assert actions is None


def test_howl_platform_blocks_vector_motion_and_sequences():
    server = make_server("howl")
    with pytest.raises(RuntimeError, match="Howl / Coyote"):
        server._enforce_platform_capability_firewall("movement_full_sweep", None)
    with pytest.raises(RuntimeError, match="Howl / Coyote"):
        server._enforce_platform_capability_firewall("", ["smoother", "movement_full_sweep"])


def test_vector_platform_blocks_howl_actions():
    server = make_server("vector")
    with pytest.raises(RuntimeError, match="ReStim / Vector"):
        server._enforce_platform_capability_firewall("howl_power_up", None)


def test_session_hub_launch_receipt_is_platform_explicit(tmp_path, monkeypatch):
    monkeypatch.setenv("APPDATA", str(tmp_path))
    hub = SessionHub()
    hub.session.platform = "howl"
    receipt = hub.launch_receipt()
    assert receipt["active_platform"] == "Howl / Coyote"
    assert receipt["vector_physical_capabilities_enabled"] is False
    assert receipt["howl_physical_capabilities_enabled"] is True
    assert receipt["gwendolyn_capability_scope"] == "Howl only"


def test_control_state_exposes_platform_output_suppression():
    state = app.ControlState()
    assert state.platform_output_suppressed is False
    assert state.active_execution_platform == "vector"
    assert "platform_output_suppressed" in state.public_dict()
