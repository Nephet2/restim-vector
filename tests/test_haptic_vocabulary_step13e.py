from pathlib import Path
from restim_vector.app import ControlState

APP = Path(__file__).parents[1] / "src" / "restim_vector" / "app.py"
TEXT = APP.read_text(encoding="utf-8")


def test_reverse_defaults_off():
    state = ControlState()
    assert state.circular_reverse is False


def test_reverse_control_and_backend_are_present():
    assert 'id="circularReverse"' in TEXT
    assert 'reverse:circularReverse.checked' in TEXT
    assert 'self.state.circular_reverse = bool' in TEXT


def test_live_dot_and_toggle_are_removed():
    assert 'id="motionLive"' not in TEXT
    assert 'id="showMotionLive"' not in TEXT


def test_compact_darling_start_stop_handlers_exist():
    assert 'darlingStart.onclick=async()' in TEXT
    assert 'post(`/api/darling/start/${darlingWaveform}`' in TEXT
    assert 'darlingStop.onclick=async()' in TEXT
    assert 'Darling preview running; downstream output remains neutral.' in TEXT


def test_static_range_display_is_rotated_180_degrees():
    assert 'const theta=-Math.PI/2-Number(angle)*Math.PI/180' in TEXT
