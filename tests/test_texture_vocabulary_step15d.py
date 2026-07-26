from restim_vector.app import (
    ControlState, ensure_texture_library, apply_texture_library_item, texture_snapshot, CONTROL_PANEL_HTML, VR_PERFORMANCE_HTML
)
from restim_vector.session_hub import SESSION_HUB_HTML


def test_factory_texture_library_and_baseline():
    state = ControlState()
    ensure_texture_library(state)
    assert state.texture_library["baseline"]["factory"] is True
    assert "more_pronounced" in state.texture_library
    apply_texture_library_item(state, "heavier")
    assert state.texture_library_active == "heavier"


def test_custom_texture_snapshot_captures_ranges_curves_and_enabled():
    state = ControlState(volume_min_pct=21, volume_max_pct=76, volume_curve="rising")
    item = texture_snapshot(state, "My Texture")
    assert item["ranges"]["volume"] == [21, 76]
    assert item["curves"]["volume"] == "rising"
    assert item["enabled"]["volume"] is True
    assert item["factory"] is False


def test_texture_library_is_visible_in_vector_and_vr():
    assert "Texture Library" in CONTROL_PANEL_HTML
    assert "/api/texture-library" in CONTROL_PANEL_HTML
    assert "/api/texture-library" in VR_PERFORMANCE_HTML


def test_preflight_is_first_card_in_session_hub_grid():
    grid = SESSION_HUB_HTML.index('<div class="grid">')
    preflight = SESSION_HUB_HTML.index('Pre-session safety and calibration')
    environment = SESSION_HUB_HTML.index('Environment setup')
    assert grid < preflight < environment
