import asyncio

from restim_vector import app


class DummyServer:
    def __init__(self):
        self.state = app.ControlState()
        app.ensure_factory_haptic_scenes(self.state)
        app.ensure_texture_library(self.state)
        self.pattern_advance_event = asyncio.Event()
        self.texture_pattern_advance_event = asyncio.Event()

    async def _stop_haptic_pattern(self, reason):
        self.state.haptic_pattern_running = False

    async def _stop_texture_pattern(self, reason):
        self.state.texture_pattern_running = False


def test_previous_movement_restores_last_scene():
    server = DummyServer()
    app.apply_haptic_scene(server.state, "full_sweep", 0)
    app.apply_gwendolyn_movement_action(server, "movement_top_focus")
    assert server.state.haptic_scene_active == "top_focus"
    label, summary = asyncio.run(app.apply_gwendolyn_relative_action(server, "previous_movement"))
    assert label == "Previous movement"
    assert server.state.haptic_scene_active == "full_sweep"
    assert "Full Sweep" in summary


def test_undo_texture_uses_current_session_history():
    server = DummyServer()
    before = (server.state.volume_min_pct, server.state.volume_max_pct)
    app.apply_gwendolyn_texture_action(server.state, "volume_up")
    assert (server.state.volume_min_pct, server.state.volume_max_pct) != before
    label, _ = asyncio.run(app.apply_gwendolyn_relative_action(server, "undo_last_texture_change"))
    assert label == "Undo last texture change"
    assert (server.state.volume_min_pct, server.state.volume_max_pct) == before


def test_context_distinguishes_pause_from_hold():
    state = app.ControlState()
    text = app.gwendolyn_live_context(state)
    assert "bear with me" in text
    assert "not" in text.lower()
    assert "previous_movement" in text


def test_relative_actions_exposed_in_tool_schema_source():
    assert "previous_movement" in app.GWENDOLYN_RELATIVE_LABELS
    assert "undo_last_texture_change" in app.GWENDOLYN_RELATIVE_LABELS
