from pathlib import Path

APP = Path('src/restim_vector/app.py').read_text(encoding='utf-8')


def test_vr_fetches_performance_model_and_renders_labels():
    assert "fetch('/api/performance-model'" in APP
    assert "sub.textContent=metaLabel(meta)" in APP
    assert "Intensity</b> is the provisional strength tendency" in APP


def test_vr_tile_metadata_is_visibly_styled():
    assert '.tile small{display:block' in APP
    assert '.tile.active small{color:#eaf4ff}' in APP


def test_vector_has_read_only_performance_summary():
    assert 'id="performanceModelSummary"' in APP
    assert 'async function refreshPerformanceModel()' in APP
    assert 'Movement: ${movementName} — Intensity' in APP
