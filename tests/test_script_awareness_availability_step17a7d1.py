from restim_vector.app import GWENDOLYN_LIVE_HTML


def test_local_script_context_polling_starts_on_page_load():
    tail = GWENDOLYN_LIVE_HTML[GWENDOLYN_LIVE_HTML.rindex('refreshVector();'):]
    assert 'refreshScriptContext();' in tail
    assert 'scriptContextTimer=setInterval(refreshScriptContext,1000)' in tail


def test_disconnect_does_not_stop_local_script_context_polling():
    block = GWENDOLYN_LIVE_HTML[
        GWENDOLYN_LIVE_HTML.index('async function disconnect'):
        GWENDOLYN_LIVE_HTML.index('function approve', GWENDOLYN_LIVE_HTML.index('async function disconnect'))
    ]
    assert 'clearInterval(scriptContextTimer)' not in block
    assert 'scriptContextTimer=null' not in block


def test_ai_publication_remains_realtime_channel_gated():
    block = GWENDOLYN_LIVE_HTML[
        GWENDOLYN_LIVE_HTML.index('function publishScriptContext'):
        GWENDOLYN_LIVE_HTML.index('async function refreshScriptContext')
    ]
    assert '!dc||dc.readyState!=="open"' in block
