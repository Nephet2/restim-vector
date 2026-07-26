from pathlib import Path

APP = Path(__file__).resolve().parents[1] / "src" / "restim_vector" / "app.py"
TEXT = APP.read_text(encoding="utf-8")


def test_step14i_visible_version():
    assert "Haptic Library Polish Step 14I" in TEXT


def test_source_handover_enabled_by_default():
    assert "source_transition_enabled: bool = True" in TEXT
    assert 'id="smoothSourceTransition" type="checkbox" checked' in TEXT


def test_haptic_library_has_consistent_indent():
    assert ".haptic-library-panel{padding-left:12px" in TEXT
    assert "director haptic-library-panel" in TEXT
    assert "padding:4px 4px 4px 12px" in TEXT
