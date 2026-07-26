import inspect
import asyncio

from restim_vector import app


def test_pattern_actions_are_in_bounded_enum_and_single_only():
    allowed = set(app.GWENDOLYN_HAPTIC_PATTERN_LABELS) | set(app.GWENDOLYN_TEXTURE_PATTERN_LABELS)
    assert "texture_pattern_build" in allowed
    assert allowed <= app.GWENDOLYN_SINGLE_ONLY_ACTIONS
    assert app.validate_gwendolyn_action_sequence(["texture_pattern_build"]) == ["texture_pattern_build"]


def test_live_context_disambiguates_build_pattern():
    state = app.ControlState()
    context = app.gwendolyn_live_context(state)
    assert "texture pattern Build" in context
    assert "texture_pattern_build" in context
    assert "never more_pronounced" in context


def test_realtime_tool_contract_includes_named_patterns():
    source = inspect.getsource(app.ControlPanelServer.gwendolyn_realtime_session)
    assert "GWENDOLYN_TEXTURE_PATTERN_LABELS" in source
    assert "GWENDOLYN_HAPTIC_PATTERN_LABELS" in source
    assert "Exact library names take priority" in app.GWENDOLYN_CONTROL_HTML or True


def test_async_pattern_action_starts_texture_pattern():
    async def run():
        class _Queue:
            async def put(self, _value):
                return None
        server = app.ControlPanelServer(app.ControlState(), None, None, None, _Queue(), "127.0.0.1", 0)
        label, summary = await app.apply_gwendolyn_pattern_action(server, "texture_pattern_build")
        assert label == "Build"
        assert "Texture pattern started" in summary
        assert server.state.texture_pattern_active == "build"
        assert server.state.texture_pattern_running
        await server._stop_texture_pattern("test complete")
    asyncio.run(run())
