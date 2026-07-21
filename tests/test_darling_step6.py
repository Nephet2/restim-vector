import pytest
from restim_vector import app


def test_preset_parameter_matrix():
    gentle_base = app.DarlingMotionEngine.preset_parameters(
        "sine", "base", "gentle"
    )
    firm_top = app.DarlingMotionEngine.preset_parameters(
        "triangle", "top", "firm"
    )
    assert gentle_base["centre"] == pytest.approx(0.25)
    assert gentle_base["amplitude"] == pytest.approx(0.22 * 0.45)
    assert gentle_base["frequency"] == pytest.approx(0.50)
    assert firm_top["centre"] == pytest.approx(0.75)
    assert firm_top["amplitude"] == pytest.approx(0.22)
    assert firm_top["frequency"] == pytest.approx(1.80)


def test_full_base_top_remain_inside_domain():
    for position in ("full", "base", "top"):
        for intensity in ("gentle", "steady", "firm"):
            p = app.DarlingMotionEngine.preset_parameters(
                "triangle", position, intensity
            )
            assert p["centre"] - p["amplitude"] >= 0.0
            assert p["centre"] + p["amplitude"] <= 1.0


def test_apply_preset_uses_controlled_transition():
    engine = app.DarlingMotionEngine()
    engine.apply_preset("triangle", "base", "steady")
    s = engine.state
    assert s.mode == "preset_transition"
    assert s.running
    assert s.pending_preset["waveform"] == "triangle"
    endpoints = [
        s.pending_preset["centre"] - s.pending_preset["amplitude"],
        s.pending_preset["centre"] + s.pending_preset["amplitude"],
    ]
    assert min(abs(s.requested_position - x) for x in endpoints) < 1e-12


def test_preset_history_and_step_back():
    engine = app.DarlingMotionEngine()
    original = engine._current_preset_selection()
    engine.apply_preset(position="base")
    assert engine.state.preset_history[-1] == original
    engine.step_back_preset()
    assert engine.state.active_position_preset == original["position"]


def test_capture_and_restore_baseline():
    engine = app.DarlingMotionEngine()
    engine.apply_preset("sine", "top", "gentle")
    engine.capture_preset_baseline()
    engine.apply_preset("triangle", "full", "firm")
    engine.restore_preset_baseline()
    assert engine.state.active_waveform_preset == "sine"
    assert engine.state.active_position_preset == "top"
    assert engine.state.active_intensity_preset == "gentle"


def test_repeat_does_not_add_history():
    engine = app.DarlingMotionEngine()
    before = len(engine.state.preset_history)
    engine.repeat_preset()
    assert len(engine.state.preset_history) == before


def test_darling_page_contains_preset_controls():
    page = app.DARLING_HTML
    assert "Motion presets" in page
    assert "Focus on base" in page
    assert "Focus on top" in page
    assert 'data-value="gentle"' in page
    assert 'data-value="steady"' in page
    assert 'data-value="firm"' in page
    assert "/api/darling/preset/step-back" in page


def test_vector_mapping_engine_unchanged_defaults():
    engine = app.PresetEngine()
    assert engine.full_scale_speed == pytest.approx(4.0)
    assert engine.min_distance == pytest.approx(0.20)
    assert engine.speed_threshold == pytest.approx(0.57)
