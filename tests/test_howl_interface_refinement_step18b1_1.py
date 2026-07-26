from restim_vector.app import HOWL_ADAPTER_HTML


def test_hwl_file_viewport_is_three_rows_deep():
    assert '.hwl-table-wrap{max-height:190px' in HOWL_ADAPTER_HTML


def test_frequency_actions_are_perceptible_and_precise_controls_remain():
    for label in ('Range −10%', 'Range +10%', 'Lower −10%', 'Lower +10%', 'Upper −10%', 'Upper +10%'):
        assert label in HOWL_ADAPTER_HTML
    assert 'Fine adjustment' in HOWL_ADAPTER_HTML
    assert 'adjustFrequency(kind)' in HOWL_ADAPTER_HTML


def test_active_performance_is_merged_into_live_status():
    live = HOWL_ADAPTER_HTML.index('Live Howl status')
    performance = HOWL_ADAPTER_HTML.index('class="performance-summary"')
    secondary = HOWL_ADAPTER_HTML.index('Secondary tools and integration')
    assert live < performance < secondary
    assert 'class="card now-playing"' not in HOWL_ADAPTER_HTML


def test_challenge_preview_sits_before_access_and_scene_ui_is_hidden():
    challenge = HOWL_ADAPTER_HTML.index('Challenge session preview')
    access = HOWL_ADAPTER_HTML.index('Gwendolyn access')
    assert challenge < access
    assert 'class="control-box scene-backend"' in HOWL_ADAPTER_HTML
    assert '.scene-backend{display:none}' in HOWL_ADAPTER_HTML
