import time

from restim_vector.app import DarlingMotionEngine


def settle(engine: DarlingMotionEngine, seconds: float = 8.0, step: float = 0.01):
    now = engine.state.last_update or time.perf_counter()
    peak_speed = 0.0
    peak_accel = 0.0
    for _ in range(int(seconds / step)):
        now += step
        state = engine.update(now)
        peak_speed = max(peak_speed, abs(state.velocity))
        peak_accel = max(peak_accel, abs(state.acceleration))
        if state.mode in {"sine", "triangle"} and not state.pending_preset:
            break
    return state, peak_speed, peak_accel


def test_position_handoff_uses_transition_governor_and_preserves_controls():
    engine = DarlingMotionEngine()
    engine.state.last_update = time.perf_counter()
    engine.state.mode = "triangle"
    engine.state.running = True
    engine.state.position = 0.90
    engine.state.tempo_current_pct = 260.0
    engine.state.tempo_target_pct = 260.0
    engine.state.intensity_current_pct = 88.0
    engine.state.intensity_target_pct = 88.0

    engine.apply_preset(position="more_base")
    assert engine.state.mode == "preset_transition"
    assert engine.state.tempo_target_pct == 260.0
    assert engine.state.intensity_target_pct == 88.0

    state, peak_speed, peak_accel = settle(engine)
    assert peak_speed <= engine.state.transition_speed_limit + 1e-6
    assert peak_accel <= engine.state.transition_acceleration_limit + 1e-6
    assert state.active_position_preset == "more_base"
    assert state.tempo_target_pct == 260.0
    assert state.intensity_target_pct == 88.0


def test_waveform_handoff_is_governed_even_with_high_engineering_limits():
    engine = DarlingMotionEngine()
    engine.state.last_update = time.perf_counter()
    engine.state.mode = "sine"
    engine.state.running = True
    engine.state.position = 0.15
    engine.state.max_speed = 20.0
    engine.state.max_acceleration = 600.0
    engine.apply_preset(waveform="triangle", position="more_top")

    _, peak_speed, peak_accel = settle(engine)
    assert peak_speed <= 0.350001
    assert peak_accel <= 1.500001


def test_step10_interface_is_simplified_and_grouped():
    from restim_vector.app import DARLING_HTML, CONTROL_PANEL_HTML

    assert "<h1>Motion control</h1>" in DARLING_HTML
    assert "governed handoffs" in DARLING_HTML
    assert ">Dry run</button>" in CONTROL_PANEL_HTML
    assert ">Enable live…</button>" in CONTROL_PANEL_HTML
    assert ">Open Darling</a>" not in CONTROL_PANEL_HTML
    assert CONTROL_PANEL_HTML.count("Gwendolyn Live") == 1
    assert "Volume range" in CONTROL_PANEL_HTML
    assert "Texture character" in CONTROL_PANEL_HTML
    assert "History and baseline" in CONTROL_PANEL_HTML
