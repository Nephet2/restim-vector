from restim_vector.app import HOWL_ADAPTER_HTML


def test_major_secondary_sections_use_progressive_disclosure():
    assert '<summary><span>Connection settings</span>' in HOWL_ADAPTER_HTML
    assert '<summary><span>HWL library</span>' in HOWL_ADAPTER_HTML
    assert '<summary><span>Transform HWL</span>' in HOWL_ADAPTER_HTML
    assert '<summary><span>Performance sources</span>' in HOWL_ADAPTER_HTML


def test_everyday_status_and_access_remain_visible():
    assert 'Howl status and control' in HOWL_ADAPTER_HTML
    assert 'Gwendolyn access' in HOWL_ADAPTER_HTML
    assert 'class="access-strip"' in HOWL_ADAPTER_HTML
