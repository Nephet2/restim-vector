from restim_vector.funscript_profiler import analyze_funscript_data
from restim_vector.app import FUNSCRIPT_PROFILER_HTML

def sample():
    return {"actions":[{"at":i*500,"pos":0 if i%2==0 else 100} for i in range(200)]}

def test_profile_contains_script_map():
    p=analyze_funscript_data(sample())
    assert len(p["timeline_samples"]) >= 240
    assert p["passages"]
    assert "transitions" in p
    assert p["map_resolution_hz"] > 0

def test_profiler_has_manual_playhead_and_links():
    assert "manual playhead" in FUNSCRIPT_PROFILER_HTML.lower()
    assert 'id="overview"' in FUNSCRIPT_PROFILER_HTML
    assert 'id="detail"' in FUNSCRIPT_PROFILER_HTML
    assert 'id="seek"' in FUNSCRIPT_PROFILER_HTML
    assert '/session-hub' in FUNSCRIPT_PROFILER_HTML
