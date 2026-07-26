from pathlib import Path

APP = Path("src/restim_vector/app.py").read_text(encoding="utf-8")

def test_dedicated_vr_route_and_navigation():
    assert 'app.router.add_get("/vr", self.vr_performance)' in APP
    assert 'VR_PERFORMANCE_HTML' in APP
    assert '<a href="/">Vector</a>' in APP
    assert '<a href="/gwendolyn/live">Gwendolyn Live</a>' in APP

def test_vr_page_has_read_only_output_and_large_libraries():
    assert 'aria-label="Current alpha beta output range"' in APP
    assert 'id="movements" class="tiles"' in APP
    assert 'id="textures" class="tiles"' in APP
    assert 'id="neutral" class="tile danger">Hard Neutral' in APP

def test_vr_uses_existing_bounded_endpoints():
    assert "post('/api/haptic-scenes/apply'" in APP
    assert "post('/api/haptic-patterns/start'" in APP
    assert "post('/api/texture/scene'" in APP
    assert "post('/api/neutral'" in APP
