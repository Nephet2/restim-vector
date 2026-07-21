from types import SimpleNamespace

import pytest

from restim_vector.app import (
    ControlState,
    DarlingMotionEngine,
    DARLING_HTML,
    GWENDOLYN_LIVE_HTML,
    ControlPanelServer,
    apply_gwendolyn_action_sequence,
    validate_gwendolyn_action_sequence,
)


def server(source="darling", neutral=False):
    return SimpleNamespace(
        state=ControlState(input_source=source, neutral_latched=neutral),
        darling=DarlingMotionEngine(),
    )


def test_one_or_two_compatible_actions_are_accepted_in_order():
    assert validate_gwendolyn_action_sequence(["darling_faster"]) == ["darling_faster"]
    assert validate_gwendolyn_action_sequence(["darling_faster", "more_rumbly"]) == [
        "darling_faster", "more_rumbly"
    ]
    assert validate_gwendolyn_action_sequence(["darling_more_top", "darling_gentler"]) == [
        "darling_more_top", "darling_gentler"
    ]


def test_conflicting_duplicate_and_overcomplex_sequences_are_rejected():
    with pytest.raises(ValueError, match="same control dimension"):
        validate_gwendolyn_action_sequence(["darling_faster", "darling_slower"])
    with pytest.raises(ValueError, match="same action"):
        validate_gwendolyn_action_sequence(["more_rumbly", "more_rumbly"])
    with pytest.raises(ValueError, match="one or two"):
        validate_gwendolyn_action_sequence(["darling_faster", "more_rumbly", "darling_firmer"])
    with pytest.raises(ValueError, match="requested alone"):
        validate_gwendolyn_action_sequence(["darling_stop", "more_rumbly"])


def test_compound_sequence_executes_darling_then_vector_without_bypassing_bounds():
    app=server()
    original=app.darling.state.tempo_target_pct
    results=apply_gwendolyn_action_sequence(app,["darling_faster","more_rumbly"])
    assert [item["action"] for item in results] == ["darling_faster","more_rumbly"]
    assert app.darling.state.tempo_target_pct > original
    assert app.state.texture_last_scene == "more_rumbly"


def test_compound_motion_requires_darling_and_hard_neutral_remains_absolute():
    with pytest.raises(RuntimeError, match="Select Darling"):
        apply_gwendolyn_action_sequence(server(source="mfp"),["darling_faster","more_rumbly"])
    with pytest.raises(RuntimeError, match="Hard Neutral"):
        apply_gwendolyn_action_sequence(server(neutral=True),["darling_faster","more_rumbly"])


def test_live_contract_supports_ordered_pairs_and_cheerful_acknowledgement():
    import inspect
    source=inspect.getsource(ControlPanelServer.gwendolyn_realtime_session)
    assert '"name": "propose_vector_actions"' in source
    assert '"maxItems": 2' in source
    assert "Acknowledge the completed change cheerfully" in GWENDOLYN_LIVE_HTML


def test_darling_presets_share_vector_like_visual_hierarchy():
    assert "Bounded motion controls" in DARLING_HTML
    assert "History and baseline" in DARLING_HTML
    assert ".preset-buttons{display:grid" in DARLING_HTML
    assert ">More Base</button>" in DARLING_HTML
    assert ">More Top</button>" in DARLING_HTML
