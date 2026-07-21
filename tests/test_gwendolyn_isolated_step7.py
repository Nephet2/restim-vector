import json
from restim_vector import app


def test_ai_schema_contains_no_action():
    request = app.build_openai_texture_request(
        app.ControlState(), "hello again", "gpt-test"
    )
    actions = request["text"]["format"]["schema"]["properties"]["action"]["enum"]
    assert "no_action" in actions


def test_parser_accepts_no_action():
    payload = {
        "output_text": json.dumps(
            {
                "action": "no_action",
                "explanation": "Hello again. No control change requested.",
            }
        )
    }
    proposal = app.parse_openai_texture_proposal(payload)
    assert proposal["action"] == "no_action"


def test_no_action_is_not_executable():
    assert "no_action" not in app.GWENDOLYN_TEXTURE_LABELS
    state = app.ControlState()
    try:
        app.apply_gwendolyn_texture_action(state, "no_action")
    except ValueError:
        pass
    else:
        raise AssertionError("no_action must not be executable")


def test_isolated_page_displays_no_action_separately():
    page = app.GWENDOLYN_CONTROL_HTML
    assert "No control change" in page
    assert "result.no_action" in page


def test_no_action_gate_occurs_before_pending_proposal():
    page = app.GWENDOLYN_CONTROL_HTML
    assert page.index("if(result.no_action)") < page.index(
        "pendingProposal=result.proposal"
    )


def test_main_operator_ui_remains_unmodified_by_no_action():
    assert "result.no_action" not in app.CONTROL_PANEL_HTML
