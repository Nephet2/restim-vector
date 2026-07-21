import pytest
from restim_vector import app


def test_tempo_presets_scale_frequency():
    slower = app.DarlingMotionEngine.preset_parameters(
        "triangle", "full", "steady", "slower"
    )
    current = app.DarlingMotionEngine.preset_parameters(
        "triangle", "full", "steady", "current"
    )
    faster = app.DarlingMotionEngine.preset_parameters(
        "triangle", "full", "steady", "faster"
    )
    assert slower["frequency"] == pytest.approx(0.70)
    assert current["frequency"] == pytest.approx(1.00)
    assert faster["frequency"] == pytest.approx(1.35)


def test_shorter_position_gets_inverse_equalisation():
    full = app.DarlingMotionEngine.preset_parameters(
        "triangle", "full", "steady", "current"
    )
    base = app.DarlingMotionEngine.preset_parameters(
        "triangle", "base", "steady", "current"
    )
    top = app.DarlingMotionEngine.preset_parameters(
        "triangle", "top", "steady", "current"
    )
    assert full["volume_equalisation_target"] == pytest.approx(1.0)
    assert base["volume_equalisation_target"] > 1.0
    assert top["volume_equalisation_target"] == pytest.approx(
        base["volume_equalisation_target"]
    )


def test_equalisation_is_opposite_motion_drive_change():
    full = app.DarlingMotionEngine.preset_parameters(
        "sine", "full", "firm", "faster"
    )
    base = app.DarlingMotionEngine.preset_parameters(
        "sine", "base", "firm", "faster"
    )
    assert full["motion_drive_proxy"] > base["motion_drive_proxy"]
    assert full["volume_equalisation_target"] < base["volume_equalisation_target"]


def test_equalisation_is_bounded():
    for waveform in ("sine", "triangle"):
        for position in ("full", "base", "top"):
            for intensity in ("gentle", "steady", "firm"):
                for tempo in ("slower", "current", "faster"):
                    p = app.DarlingMotionEngine.preset_parameters(
                        waveform, position, intensity, tempo
                    )
                    assert 0.55 <= p["volume_equalisation_target"] <= 1.85


def test_apply_preset_tracks_tempo_and_equalisation():
    engine = app.DarlingMotionEngine()
    p = engine.apply_preset(
        waveform="triangle",
        position="base",
        tempo="faster",
        intensity="steady",
    )
    s = engine.state
    assert s.active_tempo_preset == "faster"
    assert "Faster" in s.preset_status
    assert s.volume_equalisation_target == pytest.approx(
        p["volume_equalisation_target"]
    )


def test_baseline_includes_tempo():
    engine = app.DarlingMotionEngine()
    engine.apply_preset(tempo="slower")
    baseline = engine.capture_preset_baseline()
    assert baseline["tempo"] == "slower"


def test_ui_contains_tempo_and_equalisation_readout():
    page = app.DARLING_HTML
    assert 'data-dimension="tempo"' in page
    assert 'data-value="slower"' in page
    assert 'data-value="faster"' in page
    assert 'id="equalisationStatus"' in page
    assert "Counter stroke-length gain" in page


def test_control_state_exposes_equalisation():
    state = app.ControlState()
    assert state.darling_volume_equalisation_enabled is True
    assert state.darling_volume_equalisation_applied == pytest.approx(1.0)
    assert state.darling_volume_equalisation_min < 1.0
    assert state.darling_volume_equalisation_max > 1.0


def test_vector_engine_mapping_defaults_unchanged():
    engine = app.PresetEngine()
    assert engine.full_scale_speed == pytest.approx(4.0)
    assert engine.min_distance == pytest.approx(0.20)
    assert engine.speed_threshold == pytest.approx(0.57)
