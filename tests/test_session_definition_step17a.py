import json
from dataclasses import asdict

from restim_vector.session_hub import SessionHub, SessionPackage, validate_session_definition


def test_default_v2_definition_is_valid():
    result = validate_session_definition(SessionPackage())
    assert result["valid"] is True
    assert result["errors"] == []


def test_definition_rejects_inverted_volume_range():
    result = validate_session_definition(SessionPackage(volume_min=80, volume_max=20))
    assert result["valid"] is False
    assert any("minimum" in item.lower() for item in result["errors"])


def test_definition_validates_phase_shape():
    session = SessionPackage(phases=[{"name": "establish", "duration_seconds": 60}])
    assert validate_session_definition(session)["valid"] is True
    session.phases = [{"name": "", "duration_seconds": 0}]
    result = validate_session_definition(session)
    assert result["valid"] is False
    assert len(result["errors"]) == 2


def test_v1_package_migrates_to_v2(tmp_path, monkeypatch):
    monkeypatch.setenv("APPDATA", str(tmp_path / "appdata"))
    path = tmp_path / "old.session.json"
    path.write_text(json.dumps({"schema_version": 1, "name": "Old Session", "companion_profile": "Warm Encourager"}), encoding="utf-8")
    hub = SessionHub()
    hub.load_session(str(path))
    assert hub.session.schema_version == 2
    assert hub.session.name == "Old Session"
    assert hub.session.volume_min == 20
    assert hub.session.volume_max == 80


def test_named_session_serialises_v2_fields(tmp_path, monkeypatch):
    monkeypatch.setenv("APPDATA", str(tmp_path / "appdata"))
    hub = SessionHub()
    hub.settings.sessions_folder = str(tmp_path / "sessions")
    hub.session = SessionPackage(name="Definition Test", objective="Hold intensity steady", phases=[{"name": "explore", "duration_seconds": 30}])
    path = hub.save_named_session()
    payload = json.loads(path.read_text(encoding="utf-8"))
    assert payload["schema_version"] == 2
    assert payload["objective"] == "Hold intensity steady"
    assert payload["phases"][0]["name"] == "explore"
