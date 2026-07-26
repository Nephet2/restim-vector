from pathlib import Path

APP = Path("src/restim_vector/app.py").read_text(encoding="utf-8")
HUB = Path("src/restim_vector/session_hub.py").read_text(encoding="utf-8")

def test_step15a_identity_and_vr_panel():
    assert "Dedicated VR Performance Step 15B1" in APP
    assert 'href="/vr">VR Control</a>' in APP
    assert 'id="vrControl"' not in APP

def test_haptic_selection_directly_starts():
    assert "hapticLibraryList.onchange=startSelectedHaptic" in APP
    assert 'id="hapticLibraryStart" hidden' in APP

def test_session_hub_uses_generic_video_player_and_calibration_note():
    assert "Video Player executable" in HUB
    assert "video_player_arguments" in HUB
    assert "calibrate ReStim for even perceived intensity" in HUB
