from restim_vector.app import ControlState
from restim_vector.session_hub import SESSION_HUB_HTML


def test_default_volume_window_is_centred_for_headroom():
    state = ControlState()
    assert (state.volume_min_pct, state.volume_max_pct) == (20, 80)


def test_session_hub_contains_four_current_session_preflight_checks():
    assert SESSION_HUB_HTML.count('class="preflight-check"') == 4
    assert 'Launch session</button>' in SESSION_HUB_HTML
    assert 'disabled>Launch session' in SESSION_HUB_HTML
    assert 'Hard Neutral is visible and immediately accessible.' in SESSION_HUB_HTML


def test_preflight_enables_launch_only_when_all_checks_are_confirmed():
    assert 'checks.every(x=>x.checked)' in SESSION_HUB_HTML
    assert 'button.disabled=!ready' in SESSION_HUB_HTML
