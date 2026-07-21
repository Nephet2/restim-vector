from restim_vector import app


def prepared_state():
    state = app.ControlState()
    state.texture_baseline = app.capture_texture_ranges(state)
    state.texture_baseline_captured = True
    return state


def test_texture_action_records_snapshot():
    state = prepared_state()
    before = app.capture_session_snapshot(state)
    app.apply_texture_scene(state, "heavier")
    assert len(state.session_history) == 1
    assert state.session_history[-1]["ranges"] == before["ranges"]


def test_back_one_step_restores_exact_previous_ranges():
    state = prepared_state()
    before = app.capture_session_snapshot(state)
    app.apply_texture_scene(state, "heavier")
    app.step_back_session_history(state)
    assert app.capture_session_snapshot(state)["ranges"] == before["ranges"]


def test_multiple_steps_walk_back_through_history():
    state = prepared_state()
    baseline = app.capture_session_snapshot(state)["ranges"]
    app.apply_texture_scene(state, "heavier")
    heavier_once = app.capture_session_snapshot(state)["ranges"]
    app.apply_texture_scene(state, "heavier")
    app.apply_texture_scene(state, "lighter")
    app.step_back_session_history(state)
    assert app.capture_session_snapshot(state)["ranges"] != baseline
    app.step_back_session_history(state)
    assert app.capture_session_snapshot(state)["ranges"] == heavier_once


def test_repeat_current_repeats_last_texture():
    state = prepared_state()
    app.apply_texture_scene(state, "heavier")
    once = app.capture_session_snapshot(state)["ranges"]
    app.repeat_current_session_action(state)
    twice = app.capture_session_snapshot(state)["ranges"]
    assert twice != once
    assert state.texture_last_scene == "heavier"


def test_repeat_current_repeats_volume_action():
    state = prepared_state()
    app.apply_volume_window_action(state, "volume_up")
    first = app._volume_pair(state)
    app.repeat_current_session_action(state)
    assert app._volume_pair(state) != first


def test_back_without_history_is_rejected():
    state = prepared_state()
    try:
        app.step_back_session_history(state)
    except ValueError as exc:
        assert "no previous" in str(exc).lower()
    else:
        raise AssertionError("Expected empty history rejection")


def test_ai_schema_contains_history_actions():
    req = app.build_openai_texture_request(
        prepared_state(), "back one step", "gpt-test"
    )
    actions = req["text"]["format"]["schema"]["properties"]["action"]["enum"]
    assert "step_back" in actions
    assert "repeat_current" in actions


def test_manual_panel_contains_history_buttons():
    page = app.CONTROL_PANEL_HTML
    assert 'data-action="repeat_current"' in page
    assert 'data-action="step_back"' in page
