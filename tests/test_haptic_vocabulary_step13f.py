from pathlib import Path

from restim_vector.app import DarlingMotionEngine

TEXT = Path(__file__).parents[1].joinpath("src/restim_vector/app.py").read_text(encoding="utf-8")


def test_direct_sine_start_keeps_requested_frequency_in_continuous_state():
    engine = DarlingMotionEngine()
    engine.start_sine({"sine_centre": 0.5, "sine_amplitude": 0.4, "sine_frequency_hz": 4.0})
    assert engine.state.sine_frequency_hz == 4.0
    assert engine.state.tempo_current_pct == 400.0
    assert engine.state.tempo_target_pct == 400.0


def test_direct_triangle_start_keeps_requested_frequency_in_continuous_state():
    engine = DarlingMotionEngine()
    engine.start_triangle({"triangle_centre": 0.5, "triangle_amplitude": 0.4, "triangle_frequency_hz": 3.0})
    assert engine.state.triangle_frequency_hz == 3.0
    assert engine.state.tempo_current_pct == 300.0
    assert engine.state.tempo_target_pct == 300.0


def test_motion_console_has_angle_conversion_and_hz_readout():
    assert "function eventAngle(e)" in TEXT
    assert "1.00 Hz" in TEXT
    assert "darlingFrequencyHz" in TEXT
    assert 'circularReverse.disabled=!circularMode.checked' in TEXT


def test_motion_coordinate_formula_matches_server_convention():
    assert "const theta=-Math.PI/2-Number(angle)*Math.PI/180" in TEXT
    assert "theta = -math.radians(physical_deg)" in TEXT
