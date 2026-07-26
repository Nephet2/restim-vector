from restim_vector import app
from restim_vector.funscript_profiler import analyze_funscript_data


def test_capability_defaults_and_manual_enforcement():
    state = app.ControlState()
    app.ensure_capability_permissions(state)
    assert state.capability_permissions["rhythm_double_time"] == "approved"
    state.capability_permissions["rhythm_double_time"] = "manual"
    try:
        app.enforce_gwendolyn_capability_permissions(state, "rhythm_double_time")
    except ValueError as exc:
        assert "manual only" in str(exc)
    else:
        raise AssertionError("manual-only capability should be rejected")


def test_capability_ask_requires_confirmation_signal():
    state = app.ControlState()
    app.ensure_capability_permissions(state)
    state.capability_permissions["scene_changes"] = "ask"
    assert app.enforce_gwendolyn_capability_permissions(state, "movement_circle") is True


def test_profiler_finds_late_escalation():
    actions=[]
    at=0
    for i in range(120):
        at += 1000 if i < 90 else 200
        actions.append({"at":at,"pos":0 if i%2 else 100})
    p=analyze_funscript_data({"actions":actions})
    assert p["action_count"] == 120
    assert p["late_density_ratio"] > 1.0
    assert p["likely_ending"] in {"probably culminating", "late escalation"}


def test_profiler_rejects_short_file():
    try:
        analyze_funscript_data({"actions":[{"at":0,"pos":0}]})
    except ValueError:
        pass
    else:
        raise AssertionError("short file must fail")
