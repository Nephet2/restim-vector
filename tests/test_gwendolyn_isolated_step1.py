from restim_vector import app


def test_interpreter_matches_all_supported_actions():
    cases = {
        "make it more rumbly": "more_rumbly",
        "smoother": "smoother",
        "sharper": "sharper",
        "lighter": "lighter",
        "heavier": "heavier",
        "more pronounced": "more_pronounced",
        "hold this texture": "hold",
        "return to baseline": "baseline",
    }
    for phrase, action in cases.items():
        result = app.interpret_gwendolyn_texture_command(phrase)
        assert result["matched"]
        assert result["action"] == action


def test_interpreter_refuses_combined_actions():
    result = app.interpret_gwendolyn_texture_command(
        "make it smoother and heavier"
    )
    assert not result["matched"]
    assert result["ambiguous"]


def test_interpreter_does_not_guess_unknown_phrase():
    result = app.interpret_gwendolyn_texture_command(
        "do something interesting"
    )
    assert not result["matched"]
    assert not result["ambiguous"]


def test_isolated_page_is_separate_from_operator_interface():
    assert "Voice and direct command" in app.GWENDOLYN_CONTROL_HTML
    assert 'href="/"' in app.GWENDOLYN_CONTROL_HTML
    assert 'id="ranges"' not in app.GWENDOLYN_CONTROL_HTML


def test_operator_html_does_not_call_isolated_command_endpoint():
    assert "/api/gwendolyn/texture-command" not in app.CONTROL_PANEL_HTML
    assert "GWENDOLYN_CONTROL_HTML" not in app.CONTROL_PANEL_HTML
