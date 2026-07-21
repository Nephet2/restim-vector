from restim_vector import app


def test_voice_routes_to_ai_proposal_not_direct_execution():
    page = app.GWENDOLYN_CONTROL_HTML
    assert 'await requestAIInterpretation("voice")' in page
    assert 'await executeTextureCommand("voice")' not in page


def test_voice_transcript_populates_ai_input():
    page = app.GWENDOLYN_CONTROL_HTML
    assert "aiText.value=transcript" in page
    assert "commandText.value=transcript" in page


def test_voice_proposal_still_requires_manual_approval():
    page = app.GWENDOLYN_CONTROL_HTML
    assert "Execute proposal" in page
    assert "Nothing has been executed" in page
    assert "executeAIProposal" in page


def test_voice_source_is_logged_distinctly():
    page = app.GWENDOLYN_CONTROL_HTML
    assert 'source==="voice"?"Voice AI":"AI"' in page
