from restim_vector.app import CONTROL_PANEL_HTML, GWENDOLYN_LIVE_HTML


def test_vector_contains_detailed_texture_pattern_panel():
    assert 'id="texturePatternList"' in CONTROL_PANEL_HTML
    assert 'id="texturePatternStart"' in CONTROL_PANEL_HTML
    assert 'id="texturePatternStop"' in CONTROL_PANEL_HTML
    assert 'id="texturePatternNext"' in CONTROL_PANEL_HTML
    assert 'refreshTexturePatterns' in CONTROL_PANEL_HTML


def test_gwendolyn_uses_shared_navigation_and_status_language():
    assert 'class="app-nav"' in GWENDOLYN_LIVE_HTML
    assert 'class="active" href="/gwendolyn/live"' in GWENDOLYN_LIVE_HTML
    assert 'href="/vr"' in GWENDOLYN_LIVE_HTML
    assert 'id="vectorDot"' in GWENDOLYN_LIVE_HTML
    assert 'id="liveDot"' in GWENDOLYN_LIVE_HTML
