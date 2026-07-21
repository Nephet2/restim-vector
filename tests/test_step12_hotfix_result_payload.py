from restim_vector import app


def test_gwendolyn_live_completion_payload_uses_action_result_fields():
    page = app.GWENDOLYN_LIVE_HTML
    assert "label:result.label" in page
    assert 'summary:result.summary||""' in page
    assert "resultLabel" not in page
    assert "resultSummary" not in page
