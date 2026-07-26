from pathlib import Path

from restim_vector.app import ControlState, GWENDOLYN_LIVE_HTML
from restim_vector.session_hub import SessionPackage, validate_session_definition


def test_session_context_defaults_are_resolved_and_private():
    state = ControlState()
    assert state.gwendolyn_session_objective == "resolved"
    assert state.gwendolyn_user_state == "unknown"
    assert state.gwendolyn_logging_enabled is True


def test_outcome_intent_is_validated():
    session = SessionPackage(outcome_intent="resolved")
    assert validate_session_definition(session)["valid"] is True
    session.outcome_intent = "mystery"
    assert validate_session_definition(session)["valid"] is False


def test_live_page_exposes_context_and_privacy_controls():
    assert "Resolved with ramp-down" in GWENDOLYN_LIVE_HTML
    assert "report_user_state" in GWENDOLYN_LIVE_HTML
    assert "Delete current log" in GWENDOLYN_LIVE_HTML
    assert "Open log folder" in GWENDOLYN_LIVE_HTML
    assert "Save locally" in GWENDOLYN_LIVE_HTML


def test_server_has_local_log_delete_and_open_routes():
    source = Path(__file__).parents[1] / "src" / "restim_vector" / "app.py"
    text = source.read_text(encoding="utf-8")
    assert "/api/gwendolyn/session-log/delete" in text
    assert "/api/gwendolyn/session-log/open" in text
    assert "Exact spoken dialogue is not recorded" in text
