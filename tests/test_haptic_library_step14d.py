from restim_vector.app import CONTROL_PANEL_HTML, ControlState


def test_library_uses_permanently_visible_list_not_disclosure_or_popup():
    assert 'id="hapticLibraryList"' in CONTROL_PANEL_HTML
    assert 'class="library-list"' in CONTROL_PANEL_HTML
    assert 'size="6"' in CONTROL_PANEL_HTML
    assert 'id="hapticLibraryPicker"' not in CONTROL_PANEL_HTML
    assert 'hapticLibraryList.onchange' in CONTROL_PANEL_HTML


def test_handover_frequency_is_exposed_to_compact_darling_readout():
    state = ControlState()
    assert state.darling_frequency_hz == 1.0
    assert 's.darling_frequency_hz' in CONTROL_PANEL_HTML
    assert 'renderDarlingFrequency()' in CONTROL_PANEL_HTML
