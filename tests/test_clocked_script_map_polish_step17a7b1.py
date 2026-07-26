from pathlib import Path

from restim_vector.app import FUNSCRIPT_PROFILER_HTML, CONTROL_PANEL_HTML


def test_script_map_opens_from_vector_in_new_tab():
    assert 'href="/profiler" target="_blank"' in CONTROL_PANEL_HTML


def test_profiler_auto_loads_session_script_and_clock():
    assert '/api/session-script-profile' in FUNSCRIPT_PROFILER_HTML
    assert 'loadSessionScript()' in FUNSCRIPT_PROFILER_HTML
    assert 'connectClock()' in FUNSCRIPT_PROFILER_HTML


def test_clocked_map_has_progress_and_fixed_now_line():
    assert 'overviewProgress' in FUNSCRIPT_PROFILER_HTML
    assert 'style="left:35%"' in FUNSCRIPT_PROFILER_HTML
    assert "span*.35" in FUNSCRIPT_PROFILER_HTML


def test_profiler_layout_has_non_overlapping_clock_controls_and_graph_cards():
    assert 'clock-controls' in FUNSCRIPT_PROFILER_HTML
    assert 'graph-card' in FUNSCRIPT_PROFILER_HTML
    assert 'ResizeObserver' in FUNSCRIPT_PROFILER_HTML
