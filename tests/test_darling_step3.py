import math
import pytest
from restim_vector import app


def payload(**updates):
    p = {
        "max_speed": 20.0,
        "max_acceleration": 600.0,
        "hold_position": 0.5,
        "sweep_low": 0.2,
        "sweep_high": 0.8,
        "sine_centre": 0.5,
        "sine_amplitude": 0.5,
        "sine_frequency_hz": 5.0,
        "sine_phase_deg": 0.0,
    }
    p.update(updates)
    return p


def test_domain_is_fixed_zero_to_one():
    engine = app.DarlingMotionEngine()
    engine.configure(payload(min_position=0.2, max_position=0.8))
    assert engine.state.min_position == 0.0
    assert engine.state.max_position == 1.0


def test_frequency_is_preserved_when_acceleration_limits_amplitude():
    engine = app.DarlingMotionEngine()
    engine.start_sine(payload(max_acceleration=100.0))
    expected = 100.0 / ((2 * math.pi * 5.0) ** 2)
    assert engine.state.sine_frequency_hz == pytest.approx(5.0)
    assert engine.state.applied_sine_amplitude == pytest.approx(expected)
    assert engine.state.limiting_factor == "acceleration"
    assert engine.state.reshaped


def test_speed_can_limit_amplitude():
    engine = app.DarlingMotionEngine()
    engine.start_sine(payload(max_speed=5.0, max_acceleration=600.0))
    expected = 5.0 / (2 * math.pi * 5.0)
    assert engine.state.applied_sine_amplitude == pytest.approx(expected)
    assert engine.state.limiting_factor == "speed"


def test_geometry_can_limit_amplitude():
    engine = app.DarlingMotionEngine()
    engine.start_sine(payload(sine_centre=0.1, sine_amplitude=0.5, sine_frequency_hz=1.0))
    assert engine.state.applied_sine_amplitude == pytest.approx(0.1)
    assert engine.state.limiting_factor == "geometric range"


def test_requested_and_planned_trace_diverge_after_reshape():
    engine = app.DarlingMotionEngine()
    engine.start_sine(payload(max_acceleration=100.0, sine_phase_deg=90.0))
    start = engine.state.sine_started_at
    engine.update(start + 0.01)
    assert engine.state.requested_position != pytest.approx(engine.state.position)


def test_ui_has_collapsible_sections_and_no_position_limit_inputs():
    page = app.DARLING_HTML
    assert "<details open><summary>Motion state</summary>" in page
    assert "<details open><summary>Motion block</summary>" in page
    assert 'id="minPosition"' not in page
    assert 'id="maxPosition"' not in page
    assert "Position domain: 0.000–1.000" in page
    assert "preserves frequency and reduces amplitude" in page
