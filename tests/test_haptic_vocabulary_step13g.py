from pathlib import Path

APP_TEXT = Path(__file__).parents[1].joinpath("src/restim_vector/app.py").read_text(encoding="utf-8")
HUB_TEXT = Path(__file__).parents[1].joinpath("src/restim_vector/session_hub.py").read_text(encoding="utf-8")


def test_visible_navigation_no_longer_exposes_darling_surface():
    assert '<a href="/darling">Darling</a>' not in HUB_TEXT
    assert '<a href="/darling" aria-current="page">Darling</a>' not in APP_TEXT
    assert '<a class="live-launch" href="/session-hub">Session Hub</a>' in APP_TEXT


def test_compact_darling_generator_remains_in_vector():
    assert 'id="darlingCompact"' in APP_TEXT
    assert 'id="sourceDarling"' in APP_TEXT


def test_selecting_darling_clears_stale_generator_state():
    assert 'self.darling.hard_stop()' in APP_TEXT
    assert 'Stop Darling before selecting it as Vector input' not in APP_TEXT


def test_path_mapping_uses_calibrated_restim_anchors():
    assert 'physical_deg = ui_angle_deg * (135.0 / 120.0)' in APP_TEXT
    assert 'physical_deg = 135.0 + (ui_angle_deg - 120.0) * (90.0 / 120.0)' in APP_TEXT
    assert 'theta = -math.radians(physical_deg)' in APP_TEXT
