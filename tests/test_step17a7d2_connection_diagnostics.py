from restim_vector.app import GWENDOLYN_LIVE_HTML


def test_connection_diagnostics_and_recovery_are_present():
    assert 'id="connectionDiagnostics"' in GWENDOLYN_LIVE_HTML
    assert 'ICE connection' in GWENDOLYN_LIVE_HTML
    assert 'Realtime data channel error' in GWENDOLYN_LIVE_HTML
    assert 'Automatic reconnect scheduled' in GWENDOLYN_LIVE_HTML
    assert 'without replaying the opening line' in GWENDOLYN_LIVE_HTML


def test_reconnect_respects_neutral_fallback():
    assert 'disconnectFallback.value!=="continue"' in GWENDOLYN_LIVE_HTML
    assert 'reconnectAttempts>=1' in GWENDOLYN_LIVE_HTML
