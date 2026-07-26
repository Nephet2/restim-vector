from restim_vector.app import HOWL_ADAPTER_HTML


def test_hwl_library_is_primary_full_width_workspace():
    assert 'Primary Howl workspace' in HOWL_ADAPTER_HTML
    assert 'Local HWL library · Step 18A7A.1' in HOWL_ADAPTER_HTML
    assert 'class="card library-workspace"' in HOWL_ADAPTER_HTML
    assert 'class="hwl-table"' in HOWL_ADAPTER_HTML
    assert 'max-height:190px' in HOWL_ADAPTER_HTML


def test_manual_and_secondary_howl_tools_are_separated():
    assert 'Immediate device operation' in HOWL_ADAPTER_HTML
    assert 'class="manual-grid"' in HOWL_ADAPTER_HTML
    assert 'Secondary tools and integration' in HOWL_ADAPTER_HTML
    assert 'Howl sources, synchronisation and permissions' in HOWL_ADAPTER_HTML
    assert 'class="secondary-grid"' in HOWL_ADAPTER_HTML


def test_missing_hwl_rows_have_visual_state():
    assert "missing-file" in HOWL_ADAPTER_HTML
    assert '.missing-file{' in HOWL_ADAPTER_HTML
