from pathlib import Path

APP = Path(__file__).parents[1] / "src" / "restim_vector" / "app.py"
TEXT = APP.read_text(encoding="utf-8")


def test_library_uses_defined_factory_scene_helper():
    assert "function isFactoryScene(id)" in TEXT
    assert "sceneFactory(id)" not in TEXT


def test_scene_summary_uses_stored_path_fields():
    assert "scene.path_min_deg??0" in TEXT
    assert "scene.path_max_deg??start" in TEXT
    assert "scene.path_start_deg" not in TEXT
    assert "scene.path_length_deg" not in TEXT


def test_step14h_visible_version():
    assert "Haptic Library Polish Step 14I" in TEXT
