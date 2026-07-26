import math

from restim_vector.app import ControlState, smooth_mapping_step


def test_smooth_mapping_defaults_are_preferred():
    state = ControlState()
    assert state.mapping_mode == "smooth_velocity"
    assert state.mapping_radius == 0.50
    assert state.mapping_smoothing_ms == 220


def test_smooth_mapping_limits_speed_change():
    first = smooth_mapping_step(
        now=1.02, l0=1.0, previous_l0=0.0,
        previous_speed=0.0, previous_phase=0.5, previous_at=1.0,
        smoothing_ms=220, acceleration_limit=2.0, circular=True,
    )
    assert 0.0 < first["speed"] <= 0.041
    assert 0.0 <= first["phase"] <= 1.0


def test_smooth_mapping_preserves_direction_and_wraps_circle():
    forward = smooth_mapping_step(
        now=2.02, l0=0.6, previous_l0=0.5,
        previous_speed=1.0, previous_phase=0.995, previous_at=2.0,
        smoothing_ms=100, acceleration_limit=100.0, circular=True,
    )
    assert forward["speed"] > 0
    assert 0.0 <= forward["phase"] < 1.0

    reverse = smooth_mapping_step(
        now=2.04, l0=0.4, previous_l0=0.5,
        previous_speed=-1.0, previous_phase=0.005, previous_at=2.02,
        smoothing_ms=100, acceleration_limit=100.0, circular=True,
    )
    assert reverse["speed"] < 0
    assert 0.0 <= reverse["phase"] < 1.0


def test_smooth_mapping_reflects_at_arc_endpoint_without_snap():
    result = smooth_mapping_step(
        now=3.05, l0=1.0, previous_l0=0.9,
        previous_speed=2.0, previous_phase=0.98, previous_at=3.0,
        smoothing_ms=25, acceleration_limit=100.0, circular=False,
    )
    assert 0.0 <= result["phase"] <= 1.0
    assert result["discontinuity"] >= 1
    assert result["speed"] < 0


def test_mapping_controls_are_rendered():
    from restim_vector.app import CONTROL_PANEL_HTML
    assert 'id="mappingMode"' in CONTROL_PANEL_HTML
    assert 'value="smooth_velocity"' in CONTROL_PANEL_HTML
    assert 'id="mappingSmoothing"' in CONTROL_PANEL_HTML
    assert 'id="mappingAccel"' in CONTROL_PANEL_HTML


def test_vector_header_identifies_step_17a8c():
    from restim_vector.app import CONTROL_PANEL_HTML
    assert "Core Mapping Laboratory Step 17A8C" in CONTROL_PANEL_HTML


def test_mapping_selector_is_applied_without_periodic_state_snapback():
    from restim_vector.app import CONTROL_PANEL_HTML
    assert 'mappingMode.addEventListener("change",async()=>{pathEditing=true;' in CONTROL_PANEL_HTML
    assert 'await savePath()' in CONTROL_PANEL_HTML
    assert '[mappingRadius,mappingSmoothing,mappingAccel].forEach' in CONTROL_PANEL_HTML
