from restim_vector import app


def test_vector_has_live_launch_and_ai_indicator():
    page = app.CONTROL_PANEL_HTML
    assert 'href="/gwendolyn/live"' in page
    assert 'id="aiDot"' in page
    assert "gwendolyn_live_active" in page


def test_manual_texture_scenes_are_collapsible_and_closed_by_default():
    page = app.CONTROL_PANEL_HTML
    assert '<details class="texture-strip"' in page
    assert '<summary>Manual texture scenes' in page
    assert '<details class="texture-strip" open' not in page


def test_live_auto_execute_defaults_off():
    page = app.GWENDOLYN_LIVE_HTML
    assert 'id="autoExecute" type="checkbox"' in page
    assert 'id="autoExecute" type="checkbox" checked' not in page


def test_live_auto_execute_uses_existing_bounded_endpoint():
    page = app.GWENDOLYN_LIVE_HTML
    assert 'await approve("auto")' in page
    assert "/api/gwendolyn/action" in page


def test_live_heartbeat_updates_vector_indicator():
    page = app.GWENDOLYN_LIVE_HTML
    assert "/api/gwendolyn/live-status" in page
    state = app.ControlState()
    assert state.gwendolyn_live_active is False


def test_realtime_persona_is_quieter():
    source = open(app.__file__, encoding="utf-8").read()
    assert "comfortable with silence" in source
    assert "Do not repeatedly list available controls" in source
