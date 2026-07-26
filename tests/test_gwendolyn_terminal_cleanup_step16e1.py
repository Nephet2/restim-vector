from restim_vector.app import GWENDOLYN_LIVE_HTML, validate_gwendolyn_action_sequence


def test_server_keeps_strict_single_action_validation():
    try:
        validate_gwendolyn_action_sequence(["darling_stop", "volume_down"])
    except ValueError as exc:
        assert "requested alone" in str(exc)
    else:
        raise AssertionError("Server must reject compound terminal actions")


def test_browser_isolates_safe_terminal_action_before_approval():
    assert 'const terminalPriority=new Set(["darling_stop","darling_hold","hold_current_state","stop_texture_improvisation"]);' in GWENDOLYN_LIVE_HTML
    assert 'actions=[terminal];' in GWENDOLYN_LIVE_HTML


def test_failed_proposal_is_removed_from_active_panel():
    assert 'proposalArea.textContent="No proposal pending.";' in GWENDOLYN_LIVE_HTML
    assert 'The proposed action failed and has been cleared. New requests are available.' in GWENDOLYN_LIVE_HTML
