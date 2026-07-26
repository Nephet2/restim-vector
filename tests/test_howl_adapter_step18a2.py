from pathlib import Path
from restim_vector import app


def test_howl_page_exposes_manual_bounded_controls():
    html = app.HOWL_ADAPTER_HTML
    assert "Howl Adapter · Step 18A4" in html
    assert "Manual funscript playback" in html
    assert 'type="password"' in html
    assert "/api/howl/mute" in html
    assert "/api/howl/power" in html
    assert "/api/howl/frequency" in html
    assert "/api/howl/player/start" in html
    assert "/api/howl/activities" in html
    assert "Load" in html
    assert "Load preserves the current transport state" in html
    assert 'data-step="large"' in html
    assert 'data-step="small"' in html
    assert 'data-step="10"' not in html


def test_howl_routes_and_whitelisted_upstream_endpoints_present():
    source = Path(app.__file__).read_text(encoding="utf-8")
    for route in (
        '/api/howl/mute', '/api/howl/power', '/api/howl/frequency',
        '/api/howl/player/start', '/api/howl/player/stop',
        '/api/howl/player/seek', '/api/howl/activities',
        '/api/howl/activity/load',
    ):
        assert route in source
    for endpoint in (
        'set_mute', 'increment_power', 'decrement_power', 'set_freq_range',
        'start_player', 'stop_player', 'seek', 'available_activities', 'load_activity',
    ):
        assert endpoint in source
    assert 'step_mode not in {"small", "large"}' in source
    assert '_howl_large_power_step' in source
    assert '"play": False' in source
    assert 'Authorization": f"Bearer {key}"' in source
    assert '"access_key": data["access_key"]' not in source


def test_mapping_labels_remain_neutral():
    html = app.CONTROL_PANEL_HTML
    assert "Dynamic Speed Radius" in html
    assert "Position Path — Fixed Radius" in html
    assert "Smooth Velocity Path" in html
