from pathlib import Path


def _read(path: str) -> str:
    return (Path(__file__).parents[1] / path).read_text(encoding='utf-8')


def test_session_hub_keeps_legacy_fields_hidden_for_compatibility():
    text = _read('src/restim_vector/session_hub.py')
    for label in ('Companion profile', 'Opening line', 'Session objective', 'Outcome intent'):
        assert f'<div class="field" hidden aria-hidden="true"><label>{label}</label>' in text
    assert 'Gwendolyn continuity</h2>' not in text


def test_single_instance_navigation_uses_current_workspace():
    text = _read('src/restim_vector/app.py')
    assert 'window.location.href' in text or 'location.href' in text
