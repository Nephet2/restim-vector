import asyncio
from types import SimpleNamespace
from restim_vector import app


def test_relative_actions_are_allowed_and_single_only():
    for action in app.GWENDOLYN_RELATIVE_LABELS:
        assert app.validate_gwendolyn_action_sequence([action]) == [action]
    try:
        app.validate_gwendolyn_action_sequence(["hold_current_state", "smoother"])
    except ValueError:
        pass
    else:
        raise AssertionError("relative manoeuvres must execute alone")


def test_more_variety_preserves_intensity_band():
    state = app.ControlState()
    app.ensure_texture_library(state)
    app.apply_texture_library_item(state, "baseline")
    before = app.TEXTURE_PERFORMANCE_METADATA["baseline"]["intensity"]
    label, summary = app._next_texture_same_intensity(state)
    current = state.texture_last_scene
    after = app.TEXTURE_PERFORMANCE_METADATA[current]["intensity"]
    assert after == before
    assert label
    assert "without increasing" in summary


def test_hold_stops_both_pattern_layers():
    class Server:
        def __init__(self):
            self.state = app.ControlState()
            self.state.haptic_pattern_running = True
            self.state.texture_pattern_running = True
        async def _stop_haptic_pattern(self, reason):
            self.state.haptic_pattern_running = False
            self.state.haptic_pattern_status = reason
        async def _stop_texture_pattern(self, reason):
            self.state.texture_pattern_running = False
            self.state.texture_pattern_status = reason
    server = Server()
    label, summary = asyncio.run(app.apply_gwendolyn_relative_action(server, "hold_current_state"))
    assert not server.state.haptic_pattern_running
    assert not server.state.texture_pattern_running
    assert label == "Hold current state"
    assert "held" in summary.lower()


def test_realtime_contract_names_relative_actions():
    html = app.GWENDOLYN_LIVE_HTML
    assert "hold_current_state" in html
    assert "next_movement_step" in html
    assert "next_texture_step" in html
    assert "more_variety_same_intensity" in html
