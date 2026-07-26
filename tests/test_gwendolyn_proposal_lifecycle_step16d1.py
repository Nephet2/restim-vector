from restim_vector.app import GWENDOLYN_LIVE_HTML, VR_PERFORMANCE_HTML


def test_failed_execution_is_terminal_and_clears_pending_state():
    assert 'The proposed action failed and has been cleared. New requests are available.' in GWENDOLYN_LIVE_HTML
    assert 'pendingCall=null;' in GWENDOLYN_LIVE_HTML
    assert 'status:"failed"' in GWENDOLYN_LIVE_HTML
    assert 'Do not say it is still processing.' in GWENDOLYN_LIVE_HTML


def test_vr_page_has_contextual_proposal_controls():
    assert 'id="vrProposalPanel"' in VR_PERFORMANCE_HTML
    assert 'id="vrApproveProposal"' in VR_PERFORMANCE_HTML
    assert 'id="vrRejectProposal"' in VR_PERFORMANCE_HTML
    assert 'restimVector.pendingProposal.v1' in VR_PERFORMANCE_HTML
    assert 'restim-vector-proposals' in VR_PERFORMANCE_HTML


def test_live_page_publishes_and_clears_shared_proposal_state():
    assert 'publishPendingProposal(label,rationale)' in GWENDOLYN_LIVE_HTML
    assert 'publishPendingProposal(heading,rationale)' in GWENDOLYN_LIVE_HTML
    assert 'clearSharedProposal()' in GWENDOLYN_LIVE_HTML
    assert 'proposalExecutionInFlight' in GWENDOLYN_LIVE_HTML
