from pathlib import Path

APP = Path('src/restim_vector/app.py').read_text(encoding='utf-8')


def test_single_session_lock_routes_and_realtime_guard_are_present():
    assert 'app.router.add_get("/api/gwendolyn/session-lock"' in APP
    assert 'app.router.add_post("/api/gwendolyn/session-lock"' in APP
    assert 'X-Gwendolyn-Client-ID' in APP
    assert 'This browser tab does not own the Gwendolyn live session' in APP


def test_second_tab_uses_observer_mode_and_explicit_takeover():
    assert 'Gwendolyn Live is active in another tab.' in APP
    assert 'This tab is in observer mode.' in APP
    assert 'Take over live session' in APP
    assert 'lockRequest("takeover")' in APP


def test_auto_execute_is_checked_by_default_and_connection_is_single_click_safe():
    assert '<input id="autoExecute" type="checkbox" checked>' in APP
    assert 'connectLive.disabled=true;' in APP
    assert 'const lock=await lockRequest("acquire")' in APP
