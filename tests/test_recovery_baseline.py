from restim_vector import app


def test_repeated_scene_deepens_texture():
    state = app.ControlState()
    state.texture_baseline = app.capture_texture_ranges(state)
    state.texture_baseline_captured = True
    app.apply_texture_scene(state, "more_rumbly")
    first = app.capture_texture_ranges(state)
    app.apply_texture_scene(state, "more_rumbly")
    second = app.capture_texture_ranges(state)
    assert second != first


def test_switching_scene_is_baseline_relative():
    state = app.ControlState()
    state.texture_baseline = app.capture_texture_ranges(state)
    state.texture_baseline_captured = True
    app.apply_texture_scene(state, "more_rumbly")
    app.apply_texture_scene(state, "smoother")
    switched = app.capture_texture_ranges(state)

    fresh = app.ControlState()
    fresh.texture_baseline = app.capture_texture_ranges(fresh)
    fresh.texture_baseline_captured = True
    app.apply_texture_scene(fresh, "smoother")
    assert switched == app.capture_texture_ranges(fresh)
