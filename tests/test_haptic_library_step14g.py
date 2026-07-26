from pathlib import Path

APP = Path(__file__).resolve().parents[1] / "src" / "restim_vector" / "app.py"
TEXT = APP.read_text(encoding="utf-8")


def test_library_is_loaded_at_startup():
    assert "refreshAIStatus();refreshHapticLibrary();" in TEXT


def test_library_state_is_periodically_refreshed():
    assert "setInterval(refreshHapticLibrary,2000)" in TEXT


def test_empty_library_start_is_blocked_locally():
    assert "Select a scene or pattern first." in TEXT
    assert 'if(!id||(kind!=="scene"&&kind!=="pattern"))' in TEXT
