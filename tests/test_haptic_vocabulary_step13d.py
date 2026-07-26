from pathlib import Path

APP = Path(__file__).parents[1] / "src" / "restim_vector" / "app.py"
TEXT = APP.read_text(encoding="utf-8")


def test_step13d_live_position_removed_in_step13e():
    assert 'id="motionLive"' not in TEXT
    assert 'id="showMotionLive"' not in TEXT
    assert "requestAnimationFrame(animateMotionLive)" not in TEXT
