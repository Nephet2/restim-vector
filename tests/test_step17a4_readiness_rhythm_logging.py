from pathlib import Path

from restim_vector.app import ControlState, GWENDOLYN_RELATIVE_LABELS
from restim_vector.session_hub import SessionHub


def test_rhythmic_actions_are_bounded():
    assert GWENDOLYN_RELATIVE_LABELS["rhythm_original"] == "Original rhythm"
    assert GWENDOLYN_RELATIVE_LABELS["rhythm_half_time"] == "Half time"
    assert GWENDOLYN_RELATIVE_LABELS["rhythm_double_time"] == "Double time"


def test_rhythmic_state_defaults_to_original():
    state = ControlState()
    assert state.rhythmic_mode == "original"
    assert state.rhythmic_transform_active is False
    assert state.rhythmic_transform_note == "Original rhythm"


def test_readiness_does_not_require_vector_launcher(tmp_path, monkeypatch):
    monkeypatch.setenv("APPDATA", str(tmp_path))
    hub = SessionHub()
    for name in ("player.exe", "mfp.exe", "restim.exe", "media.mp4"):
        (tmp_path / name).write_text("x", encoding="utf-8")
    script = tmp_path / "media.funscript"
    script.write_text('{"actions":[{"at":0,"pos":0},{"at":1000,"pos":100}]}', encoding="utf-8")
    hub.settings.mpc_hc = str(tmp_path / "player.exe")
    hub.settings.multifunplayer = str(tmp_path / "mfp.exe")
    hub.settings.restim = str(tmp_path / "restim.exe")
    hub.settings.vector_launcher = ""
    hub.session.media_path = str(tmp_path / "media.mp4")
    hub.session.funscript_path = str(script)
    readiness = hub.readiness()
    assert readiness["ready"] is True


def test_live_page_contains_file_logging_controls():
    source = Path(__file__).parents[1] / "src" / "restim_vector" / "app.py"
    text = source.read_text(encoding="utf-8")
    assert "Export log file" in text
    assert "/api/gwendolyn/session-log" in text
    assert "while(logEntries.length>2000)" in text
