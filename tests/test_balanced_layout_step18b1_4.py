from restim_vector.app import HOWL_ADAPTER_HTML, CAPABILITY_DEFAULTS

def test_balanced_layout_and_source_loading():
    assert 'operations-right' in HOWL_ADAPTER_HTML
    assert 'Load current HWL file' in HOWL_ADAPTER_HTML
    assert 'External score sources' in HOWL_ADAPTER_HTML
    assert 'data-hwl-select' in HOWL_ADAPTER_HTML

def test_howl_permissions_are_approved_defaults():
    for key in ('howl_playback','howl_mute','howl_power','howl_frequency','howl_activity','howl_funscript'):
        assert CAPABILITY_DEFAULTS[key] == 'approved'
