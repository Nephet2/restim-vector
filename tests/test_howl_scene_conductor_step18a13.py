from pathlib import Path
from restim_vector import app


def test_scene_conductor_ui_and_routes_present():
    html = app.HOWL_ADAPTER_HTML
    source = Path(app.__file__).read_text(encoding='utf-8')
    for token in ('id="howlScenes"', 'id="stayHowlScene"', 'id="saveCommissionTest"', 'Transition history and test logging'):
        assert token in html
    for route in ('/api/howl/scenes/run', '/api/howl/scenes/next', '/api/howl/scenes/stay', '/api/howl/transitions/replay', '/api/howl/commissioning-log'):
        assert route in source


def test_scene_recipes_and_commissioning_are_persisted_locally():
    source = Path(app.__file__).read_text(encoding='utf-8')
    assert 'howl_scenes.json' in source
    assert 'howl_commissioning.jsonl' in source
    assert 'hold_seconds' in source
    assert 'request_ms' in source
    assert 'No perceptible gap' in app.HOWL_ADAPTER_HTML
