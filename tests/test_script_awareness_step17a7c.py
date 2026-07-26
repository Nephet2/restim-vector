from restim_vector.app import GWENDOLYN_LIVE_HTML
from restim_vector.media_clock import parse_mpc_hc_variables


def test_live_page_exposes_authoritative_script_awareness():
    assert 'id="scriptAwarenessEnabled"' in GWENDOLYN_LIVE_HTML
    assert "/api/script-context" in GWENDOLYN_LIVE_HTML
    assert "Do not change physical output solely because a transition is coming" in GWENDOLYN_LIVE_HTML


def test_script_context_is_sent_as_system_context_without_response_request():
    assert 'role:"system"' in GWENDOLYN_LIVE_HTML
    assert 'type:"input_text"' in GWENDOLYN_LIVE_HTML
    assert 'response.create' not in GWENDOLYN_LIVE_HTML[GWENDOLYN_LIVE_HTML.index('function publishScriptContext'):GWENDOLYN_LIVE_HTML.index('async function refreshScriptContext')]


def test_legacy_mpc_hc_millisecond_counters_are_normalised():
    html = '''<span id="position">1992000</span><span id="duration">3694000</span><span id="statestring">Playing</span>'''
    clock = parse_mpc_hc_variables(html)
    assert clock.position_seconds == 1992.0
    assert clock.duration_seconds == 3694.0
