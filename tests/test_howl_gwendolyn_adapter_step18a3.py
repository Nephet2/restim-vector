from pathlib import Path
from restim_vector import app


def test_step18a3_exposes_howl_gwendolyn_tool_and_permissions():
    source = Path(app.__file__).read_text(encoding="utf-8")
    assert "Howl Funscript Playback Step 18A4" in source
    assert '"name": "propose_howl_action"' in source
    for action in (
        "howl_mute", "howl_unmute", "howl_play", "howl_pause", "howl_hold",
        "howl_power_up", "howl_power_down", "howl_frequency_up",
        "howl_frequency_down", "howl_load_activity_paused", "howl_load_vector_funscript_paused",
    ):
        assert action in source
    for capability in (
        "howl_playback", "howl_mute", "howl_power", "howl_frequency", "howl_activity", "howl_funscript"
    ):
        assert capability in app.CAPABILITY_DEFAULTS
        assert capability in app.CAPABILITY_LABELS


def test_howl_sensitive_capabilities_default_to_ask_first():
    assert app.CAPABILITY_DEFAULTS["howl_power"] == "approved"
    assert app.CAPABILITY_DEFAULTS["howl_frequency"] == "approved"
    assert app.CAPABILITY_DEFAULTS["howl_activity"] == "approved"
    assert app.CAPABILITY_DEFAULTS["howl_playback"] == "approved"
    assert app.CAPABILITY_DEFAULTS["howl_mute"] == "approved"


def test_howl_tool_is_bounded_and_activity_loads_paused():
    source = Path(app.__file__).read_text(encoding="utf-8")
    assert '"step": {"type": "string", "enum": ["small", "large"]}' in source
    assert '"amount": {"type": "number", "minimum": 0.01, "maximum": 0.05}' in source
    assert 'await self._howl_request("load_activity", {"name": name, "play": False})' in source
    assert 'item.name==="propose_howl_action"' in source
    assert 'A bounded Howl proposal is waiting for your approval.' in source
    assert 'confirmed:mode!=="auto"' in source


def test_howl_page_identifies_step18a3():
    assert "Howl Adapter · Step 18A4" in app.HOWL_ADAPTER_HTML
    assert "permission-governed Gwendolyn capabilities" in app.HOWL_ADAPTER_HTML
