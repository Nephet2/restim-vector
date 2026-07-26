from restim_vector.app import ControlState, LiveTarget, CONTROL_PANEL_HTML, ControlPanelServer


def test_library_uses_flat_native_options_for_reliable_opening():
    assert 'addOptions("Scene","scene"' in CONTROL_PANEL_HTML
    assert 'addOptions("Pattern","pattern"' in CONTROL_PANEL_HTML
    assert '<optgroup label="Scenes">' not in CONTROL_PANEL_HTML


def test_source_handover_is_short_and_rate_matched():
    state = ControlState()
    assert state.source_transition_seconds == 0.35
    target = LiveTarget()
    target.duration_s = 0.25
    assert ControlPanelServer._estimate_mfp_cycle_hz(target) == 2.0


def test_source_handover_ui_hides_duration_tuning():
    assert 'type="hidden" value="0.35"' in CONTROL_PANEL_HTML
    assert "Automatic rate match · short bridge" in CONTROL_PANEL_HTML
