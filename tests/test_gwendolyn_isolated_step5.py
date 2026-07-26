from restim_vector import app


def prepared_state(minimum=40, maximum=80):
    state = app.ControlState()
    app.set_channel_range(state, "volume", minimum, maximum)
    state.texture_baseline = app.capture_texture_ranges(state)
    state.texture_baseline_captured = True
    return state


def test_volume_up_shifts_whole_window_until_ceiling():
    state = prepared_state(40, 80)
    assert app.apply_volume_window_action(state, "volume_up") == (45, 85)


def test_volume_up_raises_floor_after_ceiling_reaches_100():
    state = prepared_state(80, 100)
    assert app.apply_volume_window_action(state, "volume_up") == (85, 100)


def test_volume_down_shifts_whole_window_until_floor():
    state = prepared_state(20, 80)
    assert app.apply_volume_window_action(state, "volume_down") == (15, 75)


def test_volume_down_lowers_ceiling_after_floor_reaches_zero():
    state = prepared_state(0, 60)
    assert app.apply_volume_window_action(state, "volume_down") == (0, 55)


def test_volume_range_up_widens_window():
    state = prepared_state(40, 80)
    assert app.apply_volume_window_action(state, "volume_range_up") == (35, 85)


def test_volume_range_down_narrows_window():
    state = prepared_state(40, 80)
    assert app.apply_volume_window_action(state, "volume_range_down") == (45, 75)


def test_repeating_same_volume_action_deepens():
    state = prepared_state(40, 80)
    app.apply_volume_window_action(state, "volume_up")
    assert app.apply_volume_window_action(state, "volume_up") == (50, 90)


def test_switching_volume_action_uses_current_live_window():
    state = prepared_state(40, 80)
    app.apply_volume_window_action(state, "volume_up")
    app.apply_volume_window_action(state, "volume_down")
    assert app._volume_pair(state) == (40, 80)


def test_ai_schema_contains_four_volume_actions():
    request = app.build_openai_texture_request(
        app.ControlState(), "lower the volume", "gpt-test"
    )
    actions = request["text"]["format"]["schema"]["properties"]["action"]["enum"]
    for action in (
        "volume_up",
        "volume_down",
        "volume_range_up",
        "volume_range_down",
    ):
        assert action in actions


def test_manual_operator_page_contains_four_volume_buttons():
    page = app.CONTROL_PANEL_HTML
    assert 'data-action="volume_up"' in page
    assert 'data-action="volume_down"' in page
    assert 'data-action="volume_range_up"' in page
    assert 'data-action="volume_range_down"' in page
