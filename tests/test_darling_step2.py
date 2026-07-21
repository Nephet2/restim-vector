import math
import pytest
from restim_vector import app


def valid_payload(**overrides):
    data = {
        "min_position": 0.0,
        "max_position": 1.0,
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
    data.update(overrides)
    return data


def test_full_range_five_hz_requirements():
    speed, acceleration = app.DarlingMotionEngine.sine_requirements(0.5, 5.0)
    assert speed == pytest.approx(5 * math.pi, rel=1e-8)
    assert acceleration == pytest.approx(50 * math.pi * math.pi, rel=1e-8)


def test_sine_five_hz_is_feasible_at_engineering_limits():
    engine = app.DarlingMotionEngine()
    engine.start_sine(valid_payload())
    assert engine.state.running
    assert engine.state.mode == "sine"
    assert engine.state.feasible


def test_sine_is_exact_and_not_rate_limited():
    engine = app.DarlingMotionEngine()
    engine.start_sine(valid_payload(sine_phase_deg=90))
    start = engine.state.sine_started_at
    engine.update(start + 0.05)
    expected = 0.5 + 0.5 * math.sin(2 * math.pi * 5 * 0.05 + math.pi / 2)
    assert engine.state.position == pytest.approx(expected, abs=1e-8)


def test_impossible_sine_is_gracefully_reshaped():
    engine = app.DarlingMotionEngine()
    engine.start_sine(valid_payload(max_speed=10, max_acceleration=100))
    assert engine.state.running
    assert engine.state.reshaped
    assert engine.state.sine_frequency_hz == 5.0
    assert engine.state.applied_sine_amplitude < engine.state.requested_sine_amplitude



def test_fixed_domain_ignores_legacy_min_max_and_remains_recoverable():
    engine = app.DarlingMotionEngine()
    engine.start_sweep(valid_payload(min_position=0.9, max_position=0.1))
    assert engine.state.min_position == 0.0
    assert engine.state.max_position == 1.0
    assert engine.state.running



def test_reject_exposes_error_without_freezing_engine():
    engine = app.DarlingMotionEngine()
    engine.reject("bad range")
    assert engine.state.validation_error == "bad range"
    engine.start_hold(valid_payload())
    assert engine.state.validation_error == ""
    assert engine.state.running


def test_darling_page_has_sine_and_wheel_inputs():
    page = app.DARLING_HTML
    assert '<option value="sine"' in page
    assert "installWheelInput" in page
    assert "Applied peak speed" in page
    assert "preserves frequency and reduces amplitude" in page
    assert "/api/darling/start/${type}" in page


def test_darling_remains_offline():
    engine = app.DarlingMotionEngine()
    assert engine.state.output_connected is False
    assert "Vector handoff" in app.DARLING_HTML
