import asyncio
from pathlib import Path

from restim_vector.app import ControlState, apply_gwendolyn_relative_action, CONTROL_PANEL_HTML


class DummyServer:
    def __init__(self):
        self.state = ControlState()


def test_reverse_direction_toggles_active_circle():
    server = DummyServer()
    server.state.circular_mode = True
    server.state.circular_reverse = False
    before = server.state.haptic_geometry_revision
    label, summary = asyncio.run(apply_gwendolyn_relative_action(server, "reverse_direction"))
    assert label == "Reverse direction"
    assert server.state.circular_reverse is True
    assert server.state.haptic_geometry_revision == before + 1
    assert "reverse" in summary.lower()


def test_reverse_direction_rejects_non_circle():
    server = DummyServer()
    server.state.circular_mode = False
    try:
        asyncio.run(apply_gwendolyn_relative_action(server, "reverse_direction"))
    except RuntimeError as exc:
        assert "circular" in str(exc).lower()
    else:
        raise AssertionError("Expected reverse direction to reject non-circular movement")


def test_compact_library_layout_is_present():
    html = CONTROL_PANEL_HTML
    assert 'class="library-trio"' in html
    assert html.count('class="library-list" size="4"') >= 3
    assert 'reverse_direction' in Path(__file__).parents[1].joinpath('src/restim_vector/app.py').read_text()
