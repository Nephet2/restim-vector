from restim_vector.app import ControlState, CONTROL_PANEL_HTML, VR_PERFORMANCE_HTML


def test_manual_rhythm_state_defaults_are_public():
    state = ControlState()
    public = state.public_dict()
    assert public["rhythmic_mode"] == "original"
    assert public["rhythmic_control_source"] == "startup"
    assert public["operating_mode"] == "manual"


def test_vector_page_exposes_manual_rhythm_without_obsolete_operating_mode_ui():
    assert 'name="rhythmicMode" value="half_time"' in CONTROL_PANEL_HTML
    assert 'name="rhythmicMode" value="original"' in CONTROL_PANEL_HTML
    assert 'name="rhythmicMode" value="double_time"' in CONTROL_PANEL_HTML
    assert 'id="operatingMode"' not in CONTROL_PANEL_HTML
    assert '/api/rhythmic-mode' in CONTROL_PANEL_HTML
    assert '/api/operating-mode' not in CONTROL_PANEL_HTML


def test_vr_page_exposes_manual_rhythm_controls():
    assert 'data-vr-rhythm="half_time"' in VR_PERFORMANCE_HTML
    assert 'data-vr-rhythm="original"' in VR_PERFORMANCE_HTML
    assert 'data-vr-rhythm="double_time"' in VR_PERFORMANCE_HTML
    assert '/api/rhythmic-mode' in VR_PERFORMANCE_HTML
