from pathlib import Path
from restim_vector import app
from restim_vector.session_hub import SESSION_HUB_HTML, SessionPackage, validate_session_definition


def test_session_definition_has_explicit_platform():
    assert SessionPackage().platform == "vector"
    assert validate_session_definition(SessionPackage(platform="howl"))["valid"]
    assert not validate_session_definition(SessionPackage(platform="other"))["valid"]


def test_session_hub_exposes_platform_specific_preflight():
    assert 'id="platform"' in SESSION_HUB_HTML
    assert 'ReStim / Vector' in SESSION_HUB_HTML
    assert 'Howl / Coyote' in SESSION_HUB_HTML
    assert 'id="vectorChecks"' in SESSION_HUB_HTML
    assert 'id="howlChecks"' in SESSION_HUB_HTML


def test_howl_page_has_session_clock_following_and_local_permissions():
    html = app.HOWL_ADAPTER_HTML
    assert 'id="followClock"' in html
    assert 'Drift tolerance' in html
    assert 'id="howlPermissions"' in html
    assert '/api/session-clock' in html


def test_session_clock_route_is_registered():
    source = Path(app.__file__).read_text(encoding="utf-8")
    assert 'app.router.add_get("/api/session-clock", self.session_clock_get)' in source
    assert 'async def session_clock_get' in source


def test_gwendolyn_is_told_one_active_platform():
    source = Path(app.__file__).read_text(encoding="utf-8")
    assert 'Active execution platform: Howl / Coyote.' in source
    assert 'Active execution platform: ReStim / Vector.' in source
    assert 'Use only Howl capabilities' in source
