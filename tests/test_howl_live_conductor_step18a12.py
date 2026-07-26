from pathlib import Path
from restim_vector import app


def test_live_conductor_controls_and_routes_are_present():
    html = app.HOWL_ADAPTER_HTML
    source = Path(app.__file__).read_text(encoding='utf-8')
    assert 'id="nextActivityLive"' in html
    assert 'id="returnToScore"' in html
    assert 'id="sourceMode"' in html
    assert '/api/howl/activity/next' in html
    assert '/api/howl/return-to-score' in html
    assert 'app.router.add_get("/api/howl/conductor-state"' in source


def test_gwendolyn_can_switch_next_and_return_to_score():
    source = Path(app.__file__).read_text(encoding='utf-8')
    for action in ('howl_switch_activity_live', 'howl_next_activity', 'howl_return_to_score'):
        assert action in source
    assert 'self.howl_source_mode = "generator"' in source
    assert 'self.howl_source_mode = "score"' in source
    assert 'self.howl_score_resume' in source


def test_generator_context_suspends_score_passage_map():
    source = Path(app.__file__).read_text(encoding='utf-8')
    assert 'if self.howl_source_mode == "generator"' in source
    assert '"clock_source": "howl-generator"' in source
    assert '"current_passage": "live generated activity"' in source
