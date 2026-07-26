from restim_vector import app


def test_welcome_page_and_routes_are_present():
    source = open(app.__file__, encoding='utf-8').read()
    assert 'WELCOME_HTML' in source
    assert 'Welcome to Gwendolyn' in app.WELCOME_HTML
    assert 'Show Quick Start when Gwendolyn opens' in app.WELCOME_HTML
    assert 'System readiness' in app.WELCOME_HTML
    assert 'app.router.add_get("/welcome", self.welcome_page)' in source
    assert 'app.router.add_get("/api/onboarding", self.onboarding_get)' in source
    assert 'app.router.add_post("/api/onboarding", self.onboarding_set)' in source


def test_startup_uses_onboarding_preference():
    source = open(app.__file__, encoding='utf-8').read()
    assert 'def initial_browser_path' in source
    assert '"/welcome" if self._onboarding_settings().get("show_on_startup", True)' in source
    assert 'control_server.initial_browser_path()' in source
