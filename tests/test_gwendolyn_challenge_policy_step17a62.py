from restim_vector import app


def test_challenge_controls_are_visible():
    html = app.GWENDOLYN_LIVE_HTML
    assert 'id="challengePolicy"' in html
    assert 'id="outcomeTolerance"' in html
    assert 'Part of the game' in html
    assert 'X-Gwendolyn-Challenge-Policy' in html


def test_state_has_safe_challenge_defaults():
    state = app.ControlState()
    assert state.gwendolyn_challenge_policy == "protected"
    assert state.gwendolyn_outcome_tolerance == "undesirable"
