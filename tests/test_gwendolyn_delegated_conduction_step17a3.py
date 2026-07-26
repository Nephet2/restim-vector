from pathlib import Path

APP = Path(__file__).parents[1] / "src" / "restim_vector" / "app.py"
TEXT = APP.read_text(encoding="utf-8")


def test_delegated_conduction_control_and_header_are_present():
    assert 'id="delegatedLead"' in TEXT
    assert 'X-Gwendolyn-Lead-Mode' in TEXT
    assert 'delegated performance conduction' in TEXT


def test_connection_alerts_are_distinct_and_optional():
    assert 'id="audibleAlerts"' in TEXT
    assert 'playConnectionTone("connected")' in TEXT
    assert 'playConnectionTone("disconnected")' in TEXT


def test_disconnect_fallback_can_continue_or_neutralise():
    assert 'id="disconnectFallback"' in TEXT
    assert 'continue current performance' in TEXT
    assert 'latch Hard Neutral' in TEXT
    assert 'await jsonFetch("/api/neutral",{})' in TEXT


def test_delegation_does_not_transfer_safety_authority():
    assert 'The user delegates performance decisions, never safety authority.' in TEXT
    assert 'do not change something merely to demonstrate activity' in TEXT
