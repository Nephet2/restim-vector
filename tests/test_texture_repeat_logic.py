from restim_vector import app


def prepared_state():
    state = app.ControlState()
    state.texture_baseline = app.capture_texture_ranges(state)
    state.texture_baseline_captured = True
    return state


def test_repeating_same_scene_deepens_texture():
    state = prepared_state()
    app.apply_texture_scene(state, "more_rumbly")
    once = app.capture_texture_ranges(state)
    app.apply_texture_scene(state, "more_rumbly")
    twice = app.capture_texture_ranges(state)
    assert twice != once
    assert state.texture_last_summary.startswith("Deepened")


def test_switching_scene_resets_then_applies_new_scene_once():
    switched = prepared_state()
    app.apply_texture_scene(switched, "more_rumbly")
    app.apply_texture_scene(switched, "smoother")
    switched_ranges = app.capture_texture_ranges(switched)

    fresh = prepared_state()
    app.apply_texture_scene(fresh, "smoother")
    assert switched_ranges == app.capture_texture_ranges(fresh)


def test_switch_then_repeat_deepens_new_scene():
    state = prepared_state()
    app.apply_texture_scene(state, "more_rumbly")
    app.apply_texture_scene(state, "smoother")
    once = app.capture_texture_ranges(state)
    app.apply_texture_scene(state, "smoother")
    twice = app.capture_texture_ranges(state)
    assert twice != once


def test_return_to_baseline_resets_repeat_identity():
    state = prepared_state()
    app.apply_texture_scene(state, "heavier")
    app.restore_texture_baseline(state)
    app.apply_texture_scene(state, "heavier")
    after_return = app.capture_texture_ranges(state)

    fresh = prepared_state()
    app.apply_texture_scene(fresh, "heavier")
    assert after_return == app.capture_texture_ranges(fresh)
