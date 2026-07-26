from restim_vector.app import HOWL_ADAPTER_HTML


def test_hwl_map_slider_aligns_with_plotted_script_span():
    assert 'width:93.78%' in HOWL_ADAPTER_HTML
    assert 'margin:10px 3.11% 0' in HOWL_ADAPTER_HTML
    assert '--map-progress' in HOWL_ADAPTER_HTML
    assert "pos/duration*100" in HOWL_ADAPTER_HTML
    assert 'aria-label="HWL map position across full script duration"' in HOWL_ADAPTER_HTML
