from restim_vector.app import ControlState, DarlingMotionEngine


def test_source_aware_fields_are_public():
    state = ControlState().public_dict()
    assert state["rhythmic_transform_type"] == "None"
    assert state["rhythmic_source_rate_hz"] == 0.0
    assert state["rhythmic_effective_rate_hz"] == 0.0


def test_darling_phase_multiplier_doubles_phase_progression():
    base = DarlingMotionEngine()
    fast = DarlingMotionEngine()
    for engine in (base, fast):
        engine.start_sine({"sine_centre": 0.5, "sine_amplitude": 0.2, "sine_frequency_hz": 1.0, "sine_phase_deg": 0.0})
        engine.state.last_update = 10.0
    base.update(10.1, phase_rate_multiplier=1.0)
    fast.update(10.1, phase_rate_multiplier=2.0)
    assert abs(fast.state.motion_phase_cycles - 2.0 * base.state.motion_phase_cycles) < 1e-9


def test_darling_phase_multiplier_halves_phase_progression():
    normal = DarlingMotionEngine()
    slow = DarlingMotionEngine()
    for engine in (normal, slow):
        engine.start_sine({"sine_centre": 0.5, "sine_amplitude": 0.2, "sine_frequency_hz": 1.0, "sine_phase_deg": 0.0})
        engine.state.last_update = 20.0
    normal.update(20.2, phase_rate_multiplier=1.0)
    slow.update(20.2, phase_rate_multiplier=0.5)
    assert abs(slow.state.motion_phase_cycles - 0.5 * normal.state.motion_phase_cycles) < 1e-9
