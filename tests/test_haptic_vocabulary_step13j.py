from restim_vector.app import ControlState, HAPTIC_SCENE_FACTORY, ensure_factory_haptic_scenes, haptic_scene_snapshot, apply_haptic_scene

def test_factory_scenes_and_apply():
    state=ControlState()
    ensure_factory_haptic_scenes(state)
    assert set(HAPTIC_SCENE_FACTORY).issubset(state.haptic_scene_library)
    apply_haptic_scene(state, "near_circle", 4.5)
    assert state.path_min_deg == 0
    assert state.path_max_deg == 340
    assert state.circular_mode is False
    assert state.haptic_scene_transition_seconds == 4.5

def test_scene_snapshot_captures_texture_and_path():
    state=ControlState(path_min_deg=120,path_max_deg=180,volume_curve="rising")
    scene=haptic_scene_snapshot(state,"Test")
    assert scene["path_min_deg"] == 120
    assert scene["path_max_deg"] == 180
    assert scene["volume_curve"] == "rising"
    assert scene["name"] == "Test"
