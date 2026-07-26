import json
from pathlib import Path

from restim_vector.app import NativeFunscriptPlayer, CONTROL_PANEL_HTML


def test_native_interpolates_funscript(tmp_path):
    path = tmp_path / "sample.funscript"
    path.write_text(json.dumps({"actions":[{"at":0,"pos":0},{"at":1000,"pos":100},{"at":2000,"pos":0}]}), encoding="utf-8")
    player = NativeFunscriptPlayer()
    player.load(str(path))
    assert player.position_at(0.5) == 0.5
    assert player.position_at(1.5) == 0.5
    assert player.duration_s == 2.0


def test_native_source_is_visible_in_vector_ui():
    assert 'value="native"' in CONTROL_PANEL_HTML
    assert 'Native funscript' in CONTROL_PANEL_HTML
    assert 'Step 17A8A' in CONTROL_PANEL_HTML
