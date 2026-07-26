import json
from pathlib import Path

from restim_vector.app import analyze_funscript_data


def test_profiler_analyser_is_imported_and_handles_valid_payload():
    payload = {"actions": [{"at": 0, "pos": 0}, {"at": 500, "pos": 100}, {"at": 1000, "pos": 0}]}
    profile = analyze_funscript_data(payload)
    assert profile["action_count"] == 3
    assert profile["duration_seconds"] == 1.0
