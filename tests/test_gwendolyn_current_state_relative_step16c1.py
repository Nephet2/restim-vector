from restim_vector import app


def prepared_state():
    state = app.ControlState()
    app.set_channel_range(state, "volume", 20, 80)
    state.texture_baseline = app.capture_texture_ranges(state)
    state.texture_baseline_captured = True
    return state


def test_volume_up_then_down_returns_from_current_window_not_fixed_reference():
    state = prepared_state()
    assert app.apply_volume_window_action(state, "volume_up") == (25, 85)
    assert app.apply_volume_window_action(state, "volume_down") == (20, 80)
    assert "25–85% → 20–80%" in state.texture_last_summary


def test_spoken_texture_changes_stack_across_different_characters():
    state = prepared_state()
    app.apply_gwendolyn_texture_action(state, "smoother")
    after_smoother = app.capture_texture_ranges(state)
    app.apply_gwendolyn_texture_action(state, "heavier")
    after_heavier = app.capture_texture_ranges(state)

    # Heavier is applied to the smoother live state, not to the session baseline.
    assert after_heavier["carrier_frequency"][0] == after_smoother["carrier_frequency"][0] - 8
    assert after_heavier["pulse_width"][0] == after_smoother["pulse_width"][0] + 10
    assert "Relative Heavier" in state.texture_last_summary
    assert "→" in state.texture_last_summary


def test_direct_texture_library_selection_remains_baseline_referenced():
    state = prepared_state()
    app.apply_gwendolyn_texture_action(state, "smoother")
    app.apply_texture_library_item(state, "heavier")

    fresh = prepared_state()
    app.apply_texture_library_item(fresh, "heavier")
    assert app.capture_texture_ranges(state) == app.capture_texture_ranges(fresh)


def test_back_one_step_restores_pre_relative_state():
    state = prepared_state()
    before = app.capture_texture_ranges(state)
    app.apply_gwendolyn_texture_action(state, "smoother")
    app.step_back_session_history(state)
    assert app.capture_texture_ranges(state) == before
