from restim_vector.app import CONTROL_PANEL_HTML

def test_library_is_indented_and_flat():
    assert '.haptic-library-panel{padding-left:12px' in CONTROL_PANEL_HTML
    assert 'Scene","scene"' in CONTROL_PANEL_HTML
    assert 'Pattern","pattern"' in CONTROL_PANEL_HTML
    assert 'document.createElement("optgroup")' not in CONTROL_PANEL_HTML

def test_library_option_colours_are_explicit():
    assert 'color:#20252a!important' in CONTROL_PANEL_HTML
    assert 'background:#fff!important' in CONTROL_PANEL_HTML
