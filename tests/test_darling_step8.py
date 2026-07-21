import pytest
from restim_vector import app


def advance(engine, seconds, step=0.05):
    now = engine.state.last_update
    for _ in range(round(seconds / step)):
        now += step
        engine.update(now)


def running_triangle():
    engine = app.DarlingMotionEngine()
    engine.apply_preset(waveform="triangle", position="full", tempo="current", intensity="steady")
    now = engine.state.last_update
    # Complete the short transition and enter triangle motion.
    for _ in range(200):
        now += 0.01
        engine.update(now)
        if engine.state.mode == "triangle":
            break
    assert engine.state.mode == "triangle"
    return engine


def test_relative_tempo_commands_accumulate():
    engine = running_triangle()
    assert engine.adjust_tempo(-10) == pytest.approx(90.0)
    assert engine.adjust_tempo(-10) == pytest.approx(80.0)
    assert engine.adjust_tempo(10) == pytest.approx(90.0)


def test_tempo_ramps_over_three_seconds_without_step_change():
    engine = running_triangle()
    engine.adjust_tempo(-30)
    start = engine.state.tempo_current_pct
    advance(engine, 1.5)
    assert engine.state.tempo_current_pct == pytest.approx(start - 15.0, abs=0.6)
    advance(engine, 1.5)
    assert engine.state.tempo_current_pct == pytest.approx(70.0, abs=0.6)


def test_active_ramp_target_updates_in_place():
    engine = running_triangle()
    engine.adjust_tempo(-20)
    advance(engine, 0.75)
    current = engine.state.tempo_current_pct
    engine.adjust_tempo(-10)
    assert engine.state.tempo_current_pct == pytest.approx(current)
    assert engine.state.tempo_target_pct == pytest.approx(70.0)


def test_tempo_can_reach_zero_and_restart():
    engine = running_triangle()
    engine.stop_tempo()
    advance(engine, 3.2)
    assert engine.state.tempo_target_pct == 0.0
    assert engine.state.tempo_current_pct == pytest.approx(0.0, abs=0.1)
    advance(engine, 0.5)
    assert engine.state.mode == "tempo_paused"
    assert engine.state.tempo_stopped_at_endpoint is True
    engine.adjust_tempo(10)
    advance(engine, 0.4)
    assert engine.state.tempo_current_pct > 0.0


def test_intensity_commands_accumulate_and_ramp():
    engine = running_triangle()
    assert engine.adjust_intensity(-10) == pytest.approx(62.0)
    assert engine.adjust_intensity(-10) == pytest.approx(52.0)
    advance(engine, 1.5)
    assert engine.state.intensity_current_pct == pytest.approx(62.0, abs=0.6)
    advance(engine, 1.5)
    assert engine.state.intensity_current_pct == pytest.approx(52.0, abs=0.6)


def test_intensity_zero_reduces_amplitude_to_zero():
    engine = running_triangle()
    engine.adjust_intensity(-1000)
    advance(engine, 3.2)
    assert engine.state.intensity_current_pct == pytest.approx(0.0, abs=0.1)
    assert engine.state.applied_triangle_amplitude == pytest.approx(0.0, abs=0.001)


def test_tempo_upper_bound_comes_from_physical_limits():
    engine = app.DarlingMotionEngine()
    engine.state.max_speed = 0.5
    engine.state.max_acceleration = 2.0
    engine.state.active_waveform_preset = "sine"
    engine.state.intensity_target_pct = 100.0
    engine.adjust_tempo(10000)
    expected = engine.maximum_frequency_for("sine", 0.45, 0.5, 2.0) * 100.0
    assert engine.state.tempo_target_pct == pytest.approx(expected)


def test_step8_ui_exposes_current_and_target_readouts():
    page = app.DARLING_HTML
    for marker in ("tempoCurrent", "tempoTarget", "tempoMaximum", "intensityCurrent", "intensityTarget"):
        assert f'id="{marker}"' in page
    assert 'data-control="tempo"' in page
    assert 'data-control="intensity"' in page
    assert "/api/darling/continuous" in page


def test_vector_mapping_defaults_still_unchanged_step8():
    engine = app.PresetEngine()
    assert engine.full_scale_speed == pytest.approx(4.0)
    assert engine.min_distance == pytest.approx(0.20)
    assert engine.speed_threshold == pytest.approx(0.57)

def test_waveform_change_preserves_live_tempo_and_intensity_targets():
    engine = running_triangle()
    engine.adjust_tempo(80)
    engine.adjust_intensity(18)
    tempo_target = engine.state.tempo_target_pct
    intensity_target = engine.state.intensity_target_pct
    engine.apply_preset(waveform="sine")
    assert engine.state.tempo_target_pct == pytest.approx(tempo_target)
    assert engine.state.intensity_target_pct == pytest.approx(intensity_target)


def test_position_change_preserves_live_tempo_and_intensity_targets():
    engine = running_triangle()
    engine.adjust_tempo(60)
    engine.adjust_intensity(-12)
    tempo_target = engine.state.tempo_target_pct
    intensity_target = engine.state.intensity_target_pct
    engine.apply_preset(position="base")
    assert engine.state.tempo_target_pct == pytest.approx(tempo_target)
    assert engine.state.intensity_target_pct == pytest.approx(intensity_target)


def test_relative_tempo_accelerates_proportionally_at_high_targets():
    engine = running_triangle()
    engine.state.tempo_target_pct = 400.0
    target = engine.adjust_tempo_relative(1, "normal")
    assert target == pytest.approx(500.0)
    target = engine.adjust_tempo_relative(1, "much")
    assert target > 500.0
    assert target == pytest.approx(engine.state.tempo_max_pct)


def test_more_focused_position_landmarks_are_available():
    assert app.DarlingMotionEngine._position_spec("more_base") == pytest.approx((0.125, 0.105))
    assert app.DarlingMotionEngine._position_spec("more_top") == pytest.approx((0.875, 0.105))
    page = app.DARLING_HTML
    assert 'data-value="more_base"' in page
    assert 'data-value="more_top"' in page


def test_tempo_perception_zone_changes_to_intensity_above_crossover():
    engine = running_triangle()
    engine.state.tempo_current_pct = 400.0
    engine.state.tempo_target_pct = 400.0
    engine._refresh_continuous_parameters()
    assert engine.state.tempo_perception_zone == "Intensity"
    assert 'id="tempoZone"' in app.DARLING_HTML
