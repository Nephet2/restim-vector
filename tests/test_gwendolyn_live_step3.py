from restim_vector import app


def test_legacy_gwendolyn_panel_is_hidden_on_vector():
    page = app.CONTROL_PANEL_HTML
    assert '<details id="legacyGwendolynControl" hidden>' in page
    assert '<details open><summary>Gwendolyn control' not in page


def test_vector_keeps_live_launch():
    page = app.CONTROL_PANEL_HTML
    assert 'href="/gwendolyn/live"' in page
    assert '>Gwendolyn Live</a>' in page


def test_vector_keeps_ai_indicator():
    assert 'id="aiDot"' in app.CONTROL_PANEL_HTML


def test_local_safety_controls_remain_visible():
    page = app.CONTROL_PANEL_HTML
    assert 'id="neutral"' in page
    assert 'id="resume"' in page
