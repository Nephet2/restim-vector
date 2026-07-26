from pathlib import Path

APP = Path("src/restim_vector/app.py").read_text(encoding="utf-8")

def test_vr_arc_uses_directed_length_semantics():
    assert "len=state.circular_mode?360:Math.max(1,Number(state.path_max_deg??240))" in APP
    assert "end-start" not in APP.split("function renderState(){",1)[1].split("function renderLibraries",1)[0]

def test_vr_only_highlights_executing_movement():
    assert "const activeMove=state.haptic_pattern_running?state.haptic_pattern_active:state.haptic_scene_active" in APP
    assert "b.dataset.move===activeMove" in APP

def test_vr_has_return_to_texture_baseline():
    assert "baseline.textContent='Return to baseline'" in APP
    assert "post('/api/texture/baseline/restore')" in APP
