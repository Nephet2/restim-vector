import asyncio
from pathlib import Path

from restim_vector.app import (
    ControlState,
    validate_gwendolyn_action_sequence,
    GWENDOLYN_LIVE_HTML,
)


def test_baseline_may_be_serialised_before_compatible_action():
    assert validate_gwendolyn_action_sequence(["baseline", "movement_pattern_explore"]) == ["baseline", "movement_pattern_explore"]


def test_baseline_rejects_terminal_pair():
    try:
        validate_gwendolyn_action_sequence(["baseline", "end_session"])
    except ValueError as exc:
        assert "cannot be combined" in str(exc)
    else:
        raise AssertionError("terminal pairing should fail")


def test_live_page_contains_scope_simulator_and_summary():
    assert 'id="delegatedScope"' in GWENDOLYN_LIVE_HTML
    assert 'id="runSimulation"' in GWENDOLYN_LIVE_HTML
    assert 'id="exportSummary"' in GWENDOLYN_LIVE_HTML
    assert 'X-Gwendolyn-Delegated-Scope' in GWENDOLYN_LIVE_HTML
    assert 'physical_output:false' in GWENDOLYN_LIVE_HTML


def test_state_has_delegated_scope_default():
    assert ControlState().gwendolyn_delegated_scope == "movement_texture"
