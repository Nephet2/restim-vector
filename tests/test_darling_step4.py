import asyncio
import pytest
from restim_vector import app


def make_server():
    state = app.ControlState()
    latest = app.LatestState()
    target = app.LiveTarget()
    engine = app.PresetEngine()
    queue = asyncio.Queue()
    darling = app.DarlingMotionEngine()
    server = app.ControlPanelServer(
        state, latest, target, engine, queue, "127.0.0.1", 8765, darling=darling
    )
    return server, state, darling


def test_input_defaults_to_script_hub_and_dry_run():
    state = app.ControlState()
    assert state.input_source == "native"
    assert state.darling_output_mode == "dry_run"
    assert state.darling_selected is False


def test_shared_darling_engine_is_used():
    darling = app.DarlingMotionEngine()
    state = app.ControlState()
    server = app.ControlPanelServer(
        state, app.LatestState(), app.LiveTarget(), app.PresetEngine(),
        asyncio.Queue(), "127.0.0.1", 8765, darling=darling
    )
    assert server.darling is darling


def test_vector_page_has_exclusive_input_controls():
    page = app.CONTROL_PANEL_HTML
    assert 'id="sourceMfp"' in page
    assert 'id="sourceDarling"' in page
    assert "/api/input-source" in page
    assert "/api/darling/output-mode" in page
    assert "Enable Darling live" in page


def test_darling_page_has_handoff_controls():
    page = app.DARLING_HTML
    assert "Vector handoff" in page
    assert 'id="selectDarling"' in page
    assert 'id="setDryRun"' in page
    assert 'id="setLive"' in page


def test_hard_neutral_stops_darling_and_drops_to_dry_run():
    server, state, darling = make_server()
    state.input_source = "darling"
    state.darling_output_mode = "live"
    darling.start_sine({
        "max_speed": 20,
        "max_acceleration": 600,
        "hold_position": 0.5,
        "sweep_low": 0.2,
        "sweep_high": 0.8,
        "sine_centre": 0.5,
        "sine_amplitude": 0.2,
        "sine_frequency_hz": 1,
        "sine_phase_deg": 0,
    })
    asyncio.run(server.latch_neutral("test"))
    assert state.neutral_latched
    assert state.darling_output_mode == "dry_run"
    assert darling.state.running is False


def test_resume_does_not_restart_darling():
    server, state, darling = make_server()
    state.neutral_latched = True
    darling.hard_stop()

    class DummyRequest:
        pass

    asyncio.run(server.resume(DummyRequest()))
    assert state.neutral_latched is False
    assert darling.state.running is False


def test_darling_contract_fields_exist():
    state = app.ControlState()
    data = state.public_dict()
    for key in (
        "input_source", "darling_output_mode", "darling_position",
        "darling_received_position", "darling_sequence", "darling_last_seen",
        "darling_preview_alpha", "darling_preview_beta",
    ):
        assert key in data
