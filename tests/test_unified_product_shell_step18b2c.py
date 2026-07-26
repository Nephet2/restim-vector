from restim_vector.session_hub import SESSION_HUB_HTML
from restim_vector import app


def test_session_hub_is_content_focused():
    assert '<div hidden aria-hidden="true"><div class="field" hidden aria-hidden="true"><label>Companion profile</label>' in SESSION_HUB_HTML
    assert 'Initial movement' not in SESSION_HUB_HTML
    assert 'Phases (JSON)' not in SESSION_HUB_HTML
    assert 'Gwendolyn continuity' not in SESSION_HUB_HTML
    assert 'Session control' in SESSION_HUB_HTML
    assert 'Script Hub is the normal orchestration source' in SESSION_HUB_HTML

def test_session_hub_uses_shared_shell_and_omits_current_nav():
    assert 'max-width:1120px' in SESSION_HUB_HTML
    assert 'GWENDOLYN · INTELLIGENT SESSION CONDUCTOR' in SESSION_HUB_HTML
    assert 'class="active" href="/session-hub"' not in SESSION_HUB_HTML

def test_app_contains_shared_product_shell():
    source = open(app.__file__, encoding='utf-8').read()
    assert 'Step 18B2C shared Gwendolyn product shell' in source
    assert '--gw-accent:#6657d9' in source
