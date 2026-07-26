from restim_vector.app import (
    ControlState,
    ensure_library_permissions,
    enforce_gwendolyn_library_permissions,
    GWENDOLYN_LIVE_HTML,
    CONTROL_PANEL_HTML,
    ControlPanelServer,
)


def test_library_permissions_default_to_approved_and_enforce_manual_only():
    state = ControlState()
    ensure_library_permissions(state)
    assert state.library_permissions["scene:full_sweep"] == "approved"
    assert state.library_permissions["texture:baseline"] == "approved"
    assert state.library_permissions["movement_pattern:explore"] == "approved"
    assert state.library_permissions["texture_pattern:build"] == "approved"
    state.library_permissions["scene:full_sweep"] = "manual"
    try:
        enforce_gwendolyn_library_permissions(state, "movement_full_sweep")
    except ValueError as exc:
        assert "manual only" in str(exc)
    else:
        raise AssertionError("manual-only scene was not blocked")


def test_hidden_items_are_blocked_from_gwendolyn_but_ui_remains_manual():
    state = ControlState()
    ensure_library_permissions(state)
    state.library_permissions["texture_pattern:breathe"] = "hidden"
    try:
        enforce_gwendolyn_library_permissions(state, "texture_pattern_breathe")
    except ValueError as exc:
        assert "hidden from Gwendolyn" in str(exc)
    else:
        raise AssertionError("hidden texture pattern was not blocked")
    assert "Manual operation remains available" in CONTROL_PANEL_HTML


def test_replay_summary_is_deterministic():
    events = [
        {"recorded_at": "2026-07-24T01:00:00+00:00", "entry": "Peer connection → connected"},
        {"recorded_at": "2026-07-24T01:01:00+00:00", "entry": "Tool proposal → baseline"},
        {"recorded_at": "2026-07-24T01:01:01+00:00", "entry": "Auto-executed → Return to baseline"},
        {"recorded_at": "2026-07-24T01:02:00+00:00", "entry": "Execution failed: test"},
    ]
    summary = ControlPanelServer._replay_summary(events)
    assert summary["event_count"] == 4
    assert summary["proposals"] == 1
    assert summary["executed"] == 1
    assert summary["rejected_or_failed"] == 1
    assert summary["connections"] == 1
    assert summary["ending_entry"] == "Execution failed: test"


def test_replay_and_permission_surfaces_are_visible():
    assert "Session replay and review" in GWENDOLYN_LIVE_HTML
    assert "/api/gwendolyn/replay-sessions" in GWENDOLYN_LIVE_HTML
    assert "Gwendolyn library permissions" in CONTROL_PANEL_HTML
    assert "/api/library-permissions" in CONTROL_PANEL_HTML
