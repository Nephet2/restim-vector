from restim_vector.app import (
    HAPTIC_PERFORMANCE_METADATA,
    TEXTURE_PERFORMANCE_METADATA,
    performance_model_payload,
)


def test_performance_model_separates_intensity_and_novelty_levers():
    payload = performance_model_payload()
    assert payload["model"]["intensity_levers"] == [
        "volume", "stroke_rate", "anatomical_focus", "path_velocity"
    ]
    assert "texture" in payload["model"]["novelty_levers"]


def test_top_focus_default_ranks_above_base_focus():
    assert HAPTIC_PERFORMANCE_METADATA["top_focus"]["intensity"] > HAPTIC_PERFORMANCE_METADATA["base_focus"]["intensity"]


def test_texture_baseline_is_available_and_neutral():
    assert TEXTURE_PERFORMANCE_METADATA["baseline"]["character"] == "neutral"
    assert TEXTURE_PERFORMANCE_METADATA["baseline"]["intensity"] == 1
