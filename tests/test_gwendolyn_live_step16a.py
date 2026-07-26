from pathlib import Path

APP = Path(__file__).parents[1] / "src" / "restim_vector" / "app.py"
TEXT = APP.read_text(encoding="utf-8")

def test_live_page_contains_opening_and_heart_rate_controls():
    assert "Session opening" in TEXT
    assert "Connect chest strap" in TEXT
    assert "observational only" in TEXT

def test_standard_ble_heart_rate_service_is_used():
    assert 'services:["heart_rate"]' in TEXT
    assert 'getCharacteristic("heart_rate_measurement")' in TEXT

def test_heart_rate_api_and_stale_state_exist():
    assert '"/api/heart-rate"' in TEXT
    assert "async def heart_rate_update" in TEXT
    assert 'heart_rate_trend = "stale"' in TEXT
