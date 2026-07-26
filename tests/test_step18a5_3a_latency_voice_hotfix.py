from pathlib import Path

TEXT = (Path(__file__).parents[1] / "src" / "restim_vector" / "app.py").read_text(encoding="utf-8")

def test_semantic_vad_uses_high_eagerness():
    assert '"eagerness": "high"' in TEXT

def test_speech_stop_immediately_reports_transcribing():
    assert 'User speech stopped · transcribing' in TEXT

def test_response_collision_is_queued():
    assert 'realtimeResponseActive' in TEXT
    assert 'pendingAcceptedTranscriptResponse' in TEXT
    assert 'Response queued → waiting for current response to finish' in TEXT

def test_timeline_cues_do_not_collide_with_opening_or_active_response():
    assert 'Cue held · opening exchange in progress.' in TEXT
    assert 'Cue held · Gwendolyn is already speaking.' in TEXT

def test_service_tail_language_is_explicitly_prohibited():
    assert "The phrases 'I am here'" in TEXT
    assert "A simple thank you receives at most a two- or three-word acknowledgement." in TEXT
    assert "'Bear with me'" in TEXT
