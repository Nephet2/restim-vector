from pathlib import Path

APP = Path(__file__).parents[1] / "src" / "restim_vector" / "app.py"
TEXT = APP.read_text(encoding="utf-8")


def test_end_session_is_bounded_single_action():
    assert '"end_session": "End session"' in TEXT
    assert '"stop_texture_improvisation", "end_session"' in TEXT


def test_end_session_neutralises_and_disconnects():
    assert 'await server.latch_neutral("gwendolyn_end_session")' in TEXT
    assert 'if(ended)setTimeout(()=>disconnect(true),3200);' in TEXT


def test_attentive_care_has_dependency_boundary():
    assert "attentive care" in TEXT
    assert "Never encourage dependency, exclusivity" in TEXT


def test_hr_is_observational_only():
    assert "Heart-rate telemetry is observational only" in TEXT
    assert "never infer pleasure, desire, consent, distress or emotional state" in TEXT
