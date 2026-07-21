import json
from restim_vector import app


def test_ai_texture_request_has_strict_bounded_schema():
    state = app.ControlState()
    request = app.build_openai_texture_request(
        state, "make it denser but not stronger", "gpt-test"
    )
    schema = request["text"]["format"]["schema"]
    actions = schema["properties"]["action"]["enum"]
    assert "heavier" in actions
    assert "clarify" in actions
    assert "set_volume_target" not in actions
    assert schema["additionalProperties"] is False


def test_parse_ai_texture_proposal_accepts_bounded_action():
    payload = {
        "output_text": json.dumps(
            {
                "action": "heavier",
                "explanation": "Use the heavier texture scene.",
            }
        )
    }
    result = app.parse_openai_texture_proposal(payload)
    assert result["action"] == "heavier"


def test_parse_ai_texture_proposal_rejects_extra_fields():
    payload = {
        "output_text": json.dumps(
            {
                "action": "heavier",
                "explanation": "Heavier.",
                "axis_value": 99,
            }
        )
    }
    try:
        app.parse_openai_texture_proposal(payload)
    except ValueError as exc:
        assert "unsupported" in str(exc).lower()
    else:
        raise AssertionError("Expected extra field rejection")


def test_structured_action_uses_same_texture_engine():
    state = app.ControlState()
    state.texture_baseline = app.capture_texture_ranges(state)
    state.texture_baseline_captured = True
    label, _ = app.apply_gwendolyn_texture_action(
        state, "more_rumbly"
    )
    assert label == "More rumbly"
    first = app.capture_texture_ranges(state)
    app.apply_gwendolyn_texture_action(state, "more_rumbly")
    second = app.capture_texture_ranges(state)
    assert second != first


def test_ai_page_requires_approval_before_execution():
    page = app.GWENDOLYN_CONTROL_HTML
    assert "Execute proposal" in page
    assert "Nothing has been executed" in page
    assert "/api/gwendolyn/ai/interpret" in page
    assert "/api/gwendolyn/action" in page


def test_main_operator_html_is_not_given_ai_interpreter_code():
    assert "/api/gwendolyn/ai/interpret" not in app.CONTROL_PANEL_HTML
    assert "executeAIProposal" not in app.CONTROL_PANEL_HTML
