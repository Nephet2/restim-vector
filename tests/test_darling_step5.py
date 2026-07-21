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
        "sine_amplitude": 0.4,
        "sine_frequency_hz": 1.0,
        "sine_phase_deg": 0.0,
        "triangle_centre": 0.5,
        "triangle_amplitude": 0.4,
        "triangle_frequency_hz": 1.0,
        "triangle_phase_deg": 0.0,
    }
    p.update(updates)
    return p


def test_triangle_block_starts():
    engine = app.DarlingMotionEngine()
    engine.start_triangle(payload())
    assert engine.state.running
    assert engine.state.mode == "triangle"


def test_triangle_preserves_frequency_and_reduces_amplitude():
    engine = app.DarlingMotionEngine()
    engine.start_triangle(payload(
        triangle_amplitude=0.5,
        triangle_frequency_hz=5.0,
        max_speed=5.0,
        max_acceleration=100.0,
    ))
    assert engine.state.triangle_frequency_hz == pytest.approx(5.0)
    assert engine.state.applied_triangle_amplitude < 0.5
    assert engine.state.reshaped


def test_triangle_full_range_five_hz_fits_engineering_envelope():
    applied, limiting = app.DarlingMotionEngine.feasible_triangle_amplitude(
        0.5, 0.5, 5.0, 20.0, 600.0
    )
    assert applied == pytest.approx(0.5)
    assert limiting == "none"


def test_triangle_profile_starts_and_ends_at_rest():
    amplitude = 0.4
    frequency = 1.0
    peak, accel_time, cruise_time = app.DarlingMotionEngine.triangle_profile_parameters(
        amplitude, frequency, 20.0, 600.0
    )
    half_period = 1.0 / (2.0 * frequency)
    start = app.DarlingMotionEngine.triangle_half_position(
        0.0, half_period, 2 * amplitude, peak, 600.0, accel_time, cruise_time
    )
    end = app.DarlingMotionEngine.triangle_half_position(
        half_period, half_period, 2 * amplitude, peak, 600.0, accel_time, cruise_time
    )
    assert start[0] == pytest.approx(0.0)
    assert start[1] == pytest.approx(0.0)
    assert end[0] == pytest.approx(2 * amplitude)
    assert end[1] == pytest.approx(0.0)


def test_triangle_position_is_bounded():
    engine = app.DarlingMotionEngine()
    engine.start_triangle(payload(
        triangle_centre=0.5,
        triangle_amplitude=0.5,
        triangle_frequency_hz=5.0,
    ))
    start = engine.state.triangle_started_at
    for i in range(501):
        engine.update(start + i * 0.001)
        assert 0.0 <= engine.state.position <= 1.0


def test_triangle_ui_and_vector_cosmetic_indent_exist():
    assert '<option value="triangle">Triangle wave</option>' in app.DARLING_HTML
    assert 'id="triangleCentre"' in app.DARLING_HTML
    assert "Near-constant travel speed" in app.DARLING_HTML
    assert 'padding:5px 0 5px 14px' in app.CONTROL_PANEL_HTML


def test_vector_engine_math_not_changed_by_step5():
    # Existing PresetEngine remains the same class and retains the established defaults.
    engine = app.PresetEngine()
    assert engine.full_scale_speed == pytest.approx(4.0)
    assert engine.min_distance == pytest.approx(0.20)
    assert engine.speed_threshold == pytest.approx(0.57)
