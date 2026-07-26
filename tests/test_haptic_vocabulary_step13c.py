from pathlib import Path

from restim_vector.app import ControlState


def test_step13c_defaults_preserve_abc_arc():
    state = ControlState()
    assert state.path_min_deg == 0
    assert state.path_max_deg == 240
    assert state.circular_mode is False


def test_vector_page_contains_circular_motion_console():
    text = Path(__file__).parents[1].joinpath("src/restim_vector/app.py").read_text(encoding="utf-8")
    assert 'id="motionPlot"' in text
    assert 'id="motionLive"' not in text
    assert 'Circular motion' in text
    assert 'function renderPath()' in text
    assert 'href="/darling" target="_blank">Darling' not in text
