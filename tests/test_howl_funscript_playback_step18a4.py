import math
from pathlib import Path
from restim_vector import app


def test_step18a4_exposes_vector_to_howl_funscript_loading():
    html = app.HOWL_ADAPTER_HTML
    source = Path(app.__file__).read_text(encoding="utf-8")
    assert "Howl Adapter · Step 18A4" in html
    assert "Vector funscript → Howl" in html
    assert "/api/howl/funscript/load" in html
    assert 'self._howl_request("load_funscript"' in source
    assert '"play": False' in source
    assert '"funscript": funscript_json' in source
    assert 'app.router.add_post("/api/howl/funscript/load", self.howl_funscript_load)' in source


def test_proportional_large_steps_are_bounded_and_rounded():
    f = app.ControlPanelServer._howl_large_power_step
    assert f(20) == 1
    assert f(40) == 2
    assert f(50) == 3
    assert f(70) == 4
    assert f(100) == 5
    assert f(200) == 5
    assert f(None) == 1


def test_both_channels_can_receive_independent_large_steps():
    source = Path(app.__file__).read_text(encoding="utf-8")
    assert 'if channel == -1 and steps[0] != steps[1]:' in source
    assert '{"channel": 0, "step": steps[0]}' in source
    assert '{"channel": 1, "step": steps[1]}' in source


def test_gwendolyn_can_only_load_current_funscript_paused():
    source = Path(app.__file__).read_text(encoding="utf-8")
    assert "howl_load_vector_funscript_paused" in source
    assert app.CAPABILITY_DEFAULTS["howl_funscript"] == "approved"
    assert '"loop": False, "play": False' in source
