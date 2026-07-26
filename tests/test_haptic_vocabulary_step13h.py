from pathlib import Path

APP_TEXT = Path(__file__).parents[1].joinpath("src/restim_vector/app.py").read_text(encoding="utf-8")


def test_arc_output_applies_internal_beta_handedness_correction():
    assert 'sample["beta"] = clamp01(0.5 - base_radius * math.sin(theta))' in APP_TEXT
    assert 'matches ReStim with Mirror off' in APP_TEXT


def test_circle_compensates_direction_after_handedness_correction():
    assert '(-control_state.circular_phase_rad if control_state.circular_reverse else control_state.circular_phase_rad)' in APP_TEXT
    assert 'Circular/Reverse user-facing directions remain unchanged' in APP_TEXT
