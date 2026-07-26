from restim_vector import app


def test_step17a7d_ui_and_policy_present():
    html = app.GWENDOLYN_LIVE_HTML
    assert 'Step 17A7D' in app.DISPLAY_VERSION
    assert 'Anticipatory guidance' in html
    assert 'Timely concise cues' in html
    assert 'Interactive check-ins' in html
    assert 'Minimum cue spacing' in html
    assert 'Meaningful transitions only' in html
    assert 'maybeScheduleTimelineCue' in html
    assert 'yielding to recent user speech' in html
    assert 'do not change physical output from timeline information alone' in html


def test_step17a7d_defaults_are_restrained():
    html = app.GWENDOLYN_LIVE_HTML
    assert '<option value="cue" selected>Timely concise cues</option>' in html
    assert '<option value="10" selected>10 seconds</option>' in html
    assert '<option value="90" selected>90 seconds</option>' in html
    assert 'meaningfulTimelineOnly" type="checkbox" checked' in html
