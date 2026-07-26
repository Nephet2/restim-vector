import asyncio
from restim_vector.app import (
    ControlState,
    ControlPanelServer,
    HAPTIC_PATTERN_FACTORY,
    ensure_factory_haptic_scenes,
)

class Dummy:
    pass

def make_server():
    state = ControlState()
    ensure_factory_haptic_scenes(state)
    return ControlPanelServer(state, Dummy(), Dummy(), Dummy(), asyncio.Queue(), "127.0.0.1", 0), state

def test_three_factory_patterns_exist():
    assert set(HAPTIC_PATTERN_FACTORY) == {"explore", "narrow_widen", "orbit"}
    assert all(p["steps"] for p in HAPTIC_PATTERN_FACTORY.values())

def test_factory_pattern_steps_reference_factory_scenes():
    state = ControlState()
    ensure_factory_haptic_scenes(state)
    for pattern in HAPTIC_PATTERN_FACTORY.values():
        for step in pattern["steps"]:
            assert step["scene"] in state.haptic_scene_library
            assert step["hold_seconds"] > 0
            assert step["transition_seconds"] >= 0

def test_pattern_state_is_public():
    state = ControlState()
    data = state.public_dict()
    assert data["haptic_pattern_running"] is False
    assert data["haptic_pattern_status"] == "Stopped"

def test_orbit_contains_reverse_circle_step():
    assert any(step.get("circular_reverse") is True for step in HAPTIC_PATTERN_FACTORY["orbit"]["steps"])
