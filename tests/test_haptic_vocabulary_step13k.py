from restim_vector.app import CONTROL_PANEL_HTML

def test_unified_library_preserves_user_selection():
    assert 'hapticLibrarySelection' in CONTROL_PANEL_HTML
    assert 'if(!all.includes(hapticLibrarySelection))' in CONTROL_PANEL_HTML

def test_unified_library_groups_scenes_and_patterns():
    assert 'addOptions("Scene","scene"' in CONTROL_PANEL_HTML
    assert 'addOptions("Pattern","pattern"' in CONTROL_PANEL_HTML

def test_unified_library_uses_single_start_surface():
    assert 'hapticLibraryStart.onclick' in CONTROL_PANEL_HTML
    assert 'hapticLibraryNext.onclick' in CONTROL_PANEL_HTML
