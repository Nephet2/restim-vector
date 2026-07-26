from pathlib import Path

TEXT = Path('src/restim_vector/app.py').read_text(encoding='utf-8')


def test_positive_reports_are_not_adjustment_invitations():
    assert "Positive reports such as 'that feels good', 'very good', or 'I like that' are not requests for adjustment." in TEXT
    assert "Never follow praise or a positive sensation report with a list or offer of motion, intensity, volume, texture, or other controls." in TEXT


def test_realtime_reply_prioritises_companionship_over_controls():
    assert TEXT.count("Treat praise, positive sensation reports, and acknowledgements as companionship, not as invitations to adjust anything.") == 2
    assert TEXT.count("Never advertise motion, intensity, volume, or other controls unless the user explicitly asks for a change.") == 2


def test_proactive_voice_is_score_led():
    assert "prioritise anticipation, reassurance, excitement, challenge framing, or earned reinforcement tied to the score" in TEXT
