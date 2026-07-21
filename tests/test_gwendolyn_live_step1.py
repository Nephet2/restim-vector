from restim_vector import app


def test_live_page_is_separate():
    assert "Gwendolyn Live" in app.GWENDOLYN_LIVE_HTML
    assert "RTCPeerConnection" in app.GWENDOLYN_LIVE_HTML
    assert 'href="/gwendolyn"' in app.GWENDOLYN_LIVE_HTML


def test_live_page_requires_manual_approval():
    page = app.GWENDOLYN_LIVE_HTML
    assert "Approve and execute" in page
    assert "Nothing has been executed" in page
    assert "/api/gwendolyn/action" in page


def test_live_page_handles_function_calls():
    page = app.GWENDOLYN_LIVE_HTML
    assert 'item.type==="function_call"' in page
    assert "function_call_output" in page
    assert "propose_vector_action" in page


def test_live_page_does_not_embed_credentials():
    page = app.GWENDOLYN_LIVE_HTML
    assert "Authorization" not in page
    assert "Bearer " not in page


def test_realtime_action_enum_is_bounded():
    actions = sorted(app.GWENDOLYN_TEXTURE_LABELS.keys())
    assert "no_action" not in actions
    assert "more_rumbly" in actions
    assert "volume_down" in actions
    assert "step_back" in actions


def test_operator_page_has_no_realtime_code():
    assert "RTCPeerConnection" not in app.CONTROL_PANEL_HTML
    assert "/api/gwendolyn/realtime/session" not in app.CONTROL_PANEL_HTML
