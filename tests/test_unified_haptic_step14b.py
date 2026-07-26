from restim_vector.app import CONTROL_PANEL_HTML, ControlState

def test_source_transition_defaults_enabled():
    state=ControlState()
    assert state.source_transition_enabled is True
    assert state.source_transition_seconds == 0.35
    assert state.source_transition_active is False

def test_source_transition_controls_present():
    assert 'id="smoothSourceTransition"' in CONTROL_PANEL_HTML
    assert 'id="sourceTransitionSeconds"' in CONTROL_PANEL_HTML
    assert '/api/source-transition' in CONTROL_PANEL_HTML

def test_unified_haptic_library_present():
    assert 'id="hapticLibraryList"' in CONTROL_PANEL_HTML
    assert 'id="hapticLibraryStart"' in CONTROL_PANEL_HTML
    assert 'id="hapticLibraryStop"' in CONTROL_PANEL_HTML
    assert 'id="hapticLibraryNext"' in CONTROL_PANEL_HTML
