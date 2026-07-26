from restim_vector.app import HOWL_ADAPTER_HTML


def test_operational_header_is_composed():
    assert 'class="operations-layout"' in HOWL_ADAPTER_HTML
    assert 'Connection, transport and limits' in HOWL_ADAPTER_HTML
    assert 'class="performance-summary"' in HOWL_ADAPTER_HTML


def test_clock_and_access_are_flat_strips():
    assert 'class="status-strip"' in HOWL_ADAPTER_HTML
    assert 'class="access-strip"' in HOWL_ADAPTER_HTML
    assert 'class="access-details"' in HOWL_ADAPTER_HTML


def test_frequency_actions_share_one_row_on_desktop():
    assert '.frequency-panel .frequency-actions{grid-template-columns:repeat(6,minmax(0,1fr))}' in HOWL_ADAPTER_HTML


def test_howl_navigation_reuses_current_workspace_tab():
    assert 'target="gwendolyn-' not in HOWL_ADAPTER_HTML
    assert 'href="/"' in HOWL_ADAPTER_HTML
    assert 'href="/session-hub"' in HOWL_ADAPTER_HTML
    assert 'href="/gwendolyn/live"' in HOWL_ADAPTER_HTML
    assert 'href="/profiler"' in HOWL_ADAPTER_HTML
