from types import SimpleNamespace

from restim_vector import app


class FakeServer:
    def __init__(self):
        self.state = app.ControlState()
        self.state.input_source = "mfp"
        self.state.haptic_scene_transition_seconds = 3.0
        self.darling = SimpleNamespace()


def test_top_focus_is_source_independent_and_updates_authoritative_geometry():
    server = FakeServer()
    before = server.state.haptic_geometry_revision
    results = app.apply_gwendolyn_action_sequence(server, ["movement_top_focus"])
    assert results[0]["label"] == "Top Focus"
    assert server.state.input_source == "mfp"
    assert server.state.haptic_scene_active == "top_focus"
    assert server.state.path_min_deg == 315
    assert server.state.path_max_deg == 90
    assert server.state.haptic_geometry_revision == before + 1


def test_darling_source_commands_still_require_darling():
    server = FakeServer()
    try:
        app.apply_gwendolyn_action_sequence(server, ["darling_faster"])
    except RuntimeError as exc:
        assert "Darling" in str(exc)
    else:
        raise AssertionError("Darling tempo command must remain source-specific")


def test_realtime_contract_distinguishes_top_focus_from_darling_top():
    source = open(app.__file__, encoding="utf-8").read()
    assert '"movement_top_focus": "Top Focus"' in source
    assert "Use movement_top_focus" in source
    assert "darling_top unless the user explicitly" in source


def test_vector_page_forces_geometry_refresh_on_authoritative_revision():
    page = app.CONTROL_PANEL_HTML
    assert "haptic_geometry_revision" in page
    assert "geometryRevision!==lastGeometryRevision" in page
    assert "pathEditing=false" in page
