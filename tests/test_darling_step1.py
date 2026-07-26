import math
import pytest
from restim_vector import app


def test_darling_defaults_are_offline():
    engine = app.DarlingMotionEngine()
    assert engine.state.output_connected is False
    assert engine.state.running is False


def test_darling_hold_respects_limits():
    engine = app.DarlingMotionEngine()
    engine.start_hold({
        "min_position": 0.1,
        "max_position": 0.9,
        "max_speed": 0.3,
        "max_acceleration": 0.8,
        "hold_position": 0.7,
        "sweep_low": 0.2,
        "sweep_high": 0.8,
    })
    start = engine.state.last_update
    for i in range(1, 801):
        engine.update(start + i * 0.01)
    assert 0.0 <= engine.state.position <= 1.0
    assert engine.state.position == pytest.approx(0.7, abs=0.01)
    assert abs(engine.state.velocity) <= 0.3 + 1e-9
    assert abs(engine.state.acceleration) <= 0.8 + 1e-9


def test_darling_sweep_reverses_and_stays_bounded():
    engine = app.DarlingMotionEngine()
    engine.start_sweep({
        "min_position": 0.0,
        "max_position": 1.0,
        "max_speed": 0.4,
        "max_acceleration": 1.0,
        "hold_position": 0.5,
        "sweep_low": 0.25,
        "sweep_high": 0.75,
    })
    start = engine.state.last_update
    positions = []
    for i in range(1, 1601):
        engine.update(start + i * 0.01)
        positions.append(engine.state.position)
    assert min(positions) >= 0.25 - 1e-6
    assert max(positions) <= 0.75 + 1e-6
    assert min(positions) < 0.30
    assert max(positions) > 0.70


def test_darling_position_domain_is_fixed():
    engine = app.DarlingMotionEngine()
    engine.configure({"min_position": 0.8, "max_position": 0.2})
    assert engine.state.min_position == 0.0
    assert engine.state.max_position == 1.0


def test_darling_page_is_separate_and_offline():
    page = app.DARLING_HTML
    assert "Project Darling" in page
    assert "Vector handoff" in page
    assert "/api/darling/start/${type}" in page
    assert "Vector link checking" in page


def test_vector_consolidates_darling_generator_without_navigation_tab():
    page = app.CONTROL_PANEL_HTML
    assert 'href="/darling"' not in page
    assert 'id="darlingCompact"' in page
    assert "/api/darling/start/sweep" not in page
