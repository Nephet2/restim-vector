from pathlib import Path
from restim_vector import app


def test_howl_page_exposes_live_activity_switch_lab():
    html = app.HOWL_ADAPTER_HTML
    assert 'id="loadActivity"' in html
    assert 'Load makes the selected activity active' in html
    assert 'activityTransitionStatus' in html
    assert '/api/howl/activity/load' in html


def test_live_switch_is_explicit_and_preserves_paused_path():
    source = Path(app.__file__).read_text(encoding='utf-8')
    assert 'load_activity", {"name": name, "play": False}' in source
    assert 'load_activity", {"name": name, "play": True}' in source
    assert 'request_ms' in source
    assert 'before_title' in source
    assert 'after_playing' in source
    assert 'app.router.add_post("/api/howl/activity/switch"' in source
