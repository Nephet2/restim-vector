from restim_vector import app

def test_require_approval_defaults_enabled():
    page = app.GWENDOLYN_CONTROL_HTML
    assert 'id="requireApproval" type="checkbox" checked' in page

def test_auto_mode_executes_after_bounded_proposal():
    page = app.GWENDOLYN_CONTROL_HTML
    assert 'await executeAIProposal("auto")' in page
    assert page.index('await executeAIProposal("auto")') > page.index("pendingProposal=result.proposal")

def test_clarification_path_cannot_auto_execute():
    page = app.GWENDOLYN_CONTROL_HTML
    start = page.index("if(!result.proposal_available)")
    end = page.index("pendingProposal=result.proposal")
    assert "executeAIProposal" not in page[start:end]

def test_manual_approval_path_remains():
    page = app.GWENDOLYN_CONTROL_HTML
    assert 'executeAIProposal("manual")' in page
    assert "Execute proposal" in page

def test_main_vector_interface_remains_isolated():
    assert 'id="requireApproval"' not in app.CONTROL_PANEL_HTML
