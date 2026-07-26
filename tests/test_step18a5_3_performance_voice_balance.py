from pathlib import Path

TEXT = (Path(__file__).parents[1] / "src" / "restim_vector" / "app.py").read_text(encoding="utf-8")


def test_realtime_waits_for_completed_transcript_before_responding():
    assert '"create_response": False' in TEXT
    assert 'conversation.item.input_audio_transcription.completed' in TEXT
    assert 'transcriptQuality(transcript)' in TEXT
    assert 'Respond naturally to the latest accepted user transcript' in TEXT


def test_empty_or_unreliable_speech_is_not_submitted():
    assert 'Speech ignored → ${quality.reason}' in TEXT
    assert 'Speech was not submitted:' in TEXT
    assert 'unexpected recognition language' in TEXT
    assert 'recognised concise command' in TEXT


def test_microphone_input_indicator_is_visible():
    assert 'id="microphoneStatus"' in TEXT
    assert 'id="microphoneLevel"' in TEXT
    assert 'startMicrophoneMeter(localStream)' in TEXT
    assert 'Connected · input detected' in TEXT


def test_performance_voice_policy_prefers_score_grounded_language():
    assert 'Use three performance modes: anticipation' in TEXT
    assert 'earned positive reinforcement' in TEXT
    assert 'Do not repeatedly say you are here' in TEXT
    assert 'After a successful observation or affirmation, allow silence' in TEXT
