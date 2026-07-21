from types import SimpleNamespace

import pytest

from restim_vector.app import (
    ControlState,
    DarlingMotionEngine,
    DARLING_HTML,
    GWENDOLYN_DARLING_LABELS,
    apply_gwendolyn_darling_action,
    interpret_gwendolyn_darling_command,
)


def server(source="darling", neutral=False):
    return SimpleNamespace(
        state=ControlState(input_source=source, neutral_latched=neutral),
        darling=DarlingMotionEngine(),
    )


def test_strict_motion_matcher_maps_clear_commands_and_rejects_compounds():
    assert interpret_gwendolyn_darling_command("much faster")["action"] == "darling_much_faster"
    assert interpret_gwendolyn_darling_command("focus more on the top")["action"] == "darling_more_top"
    assert interpret_gwendolyn_darling_command("switch to sine")["action"] == "darling_sine"
    result = interpret_gwendolyn_darling_command("faster and gentler")
    assert result["ambiguous"] is True
    assert result["matched"] is False


def test_bounded_action_contract_preserves_darling_authority():
    app = server()
    app.darling.state.tempo_target_pct = 180.0
    app.darling.state.intensity_target_pct = 82.0
    label, _ = apply_gwendolyn_darling_action(app, "darling_more_top")
    assert label == GWENDOLYN_DARLING_LABELS["darling_more_top"]
    assert app.darling.state.active_position_preset == "more_top"
    assert app.darling.state.tempo_target_pct == 180.0
    assert app.darling.state.intensity_target_pct == 82.0


def test_motion_commands_require_darling_source_and_respect_hard_neutral():
    with pytest.raises(RuntimeError, match="Select Darling"):
        apply_gwendolyn_darling_action(server(source="mfp"), "darling_faster")
    with pytest.raises(RuntimeError, match="Hard Neutral"):
        apply_gwendolyn_darling_action(server(neutral=True), "darling_firmer")
    # Controlled stop remains available regardless of source or neutral state.
    apply_gwendolyn_darling_action(server(source="mfp", neutral=True), "darling_stop")


def test_start_stop_panel_and_advanced_sections_are_housekept():
    assert 'id="startStopPanel"' in DARLING_HTML
    assert 'id="startMotion"' in DARLING_HTML
    assert 'id="stopMotion"' in DARLING_HTML
    assert '<details><summary>Motion limits' in DARLING_HTML
    assert '<details><summary>Offline motion trace' in DARLING_HTML
    assert '/api/gwendolyn/action' in DARLING_HTML
