from restim_vector.persona_profiles import PRESETS, instruction_for, resolve_profile
from restim_vector.app import GWENDOLYN_LIVE_HTML


def test_presets_cover_intended_delivery_dimensions():
    assert {"balanced", "restrained", "warm", "playful", "commanding"} <= set(PRESETS)
    assert PRESETS["restrained"].talkativeness < PRESETS["playful"].talkativeness
    assert PRESETS["commanding"].directiveness > PRESETS["warm"].directiveness


def test_custom_values_are_clamped_and_safety_boundary_is_explicit():
    profile = resolve_profile("custom", {"warmth": 999, "talkativeness": -5})
    assert profile.warmth == 100
    assert profile.talkativeness == 0
    text = instruction_for(profile)
    assert "delivery only" in text
    assert "never changes safety" in text


def test_live_page_exposes_persona_controls_and_headers():
    assert 'id="personaProfile"' in GWENDOLYN_LIVE_HTML
    assert 'id="personaWarmth"' in GWENDOLYN_LIVE_HTML
    assert 'id="personaAnticipation"' in GWENDOLYN_LIVE_HTML
    assert 'X-Gwendolyn-Persona-Profile' in GWENDOLYN_LIVE_HTML
