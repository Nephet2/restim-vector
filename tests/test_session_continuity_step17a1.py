import json
from pathlib import Path

from restim_vector.session_hub import SessionHub


def test_continuity_persists_and_builds_passport(tmp_path, monkeypatch):
    monkeypatch.setenv('APPDATA', str(tmp_path))
    hub = SessionHub()
    hub.update_continuity({
        'relationship': {
            'preferred_name': 'the user',
            'preferred_tone': 'warm and measured',
            'behaviours_to_avoid': 'constant praise\ncustomer-service phrasing',
        },
        'proposed_acting_notes': 'Concise encouragement worked well',
        'add_session_summary': {'summary': 'Circle and quieter texture changes worked well.'},
    })
    assert hub.continuity.relationship.preferred_tone == 'warm and measured'
    assert hub.continuity.relationship.behaviours_to_avoid == ['constant praise', 'customer-service phrasing']
    hub.approve_proposed_notes()
    assert hub.continuity.proposed_acting_notes == []
    assert 'Concise encouragement worked well' in hub.continuity.approved_acting_notes
    passport = hub.continuity_context()
    assert 'the user' in passport
    assert 'Circle and quieter texture changes worked well.' in passport
    assert Path(hub.continuity_path).is_file()


def test_continuity_is_not_exported_inside_reusable_session(tmp_path, monkeypatch):
    monkeypatch.setenv('APPDATA', str(tmp_path))
    hub = SessionHub()
    sessions = tmp_path / 'sessions'
    hub.settings.sessions_folder = str(sessions)
    hub.update_continuity({'approved_acting_notes': 'Private acting note'})
    path = hub.save_named_session()
    payload = json.loads(path.read_text(encoding='utf-8'))
    assert 'continuity' not in payload
    assert 'approved_acting_notes' not in payload


def test_recent_summaries_are_bounded(tmp_path, monkeypatch):
    monkeypatch.setenv('APPDATA', str(tmp_path))
    hub = SessionHub()
    for index in range(15):
        hub.update_continuity({'add_session_summary': {'summary': f'Session {index}'}})
    assert len(hub.continuity.recent_session_summaries) == 12
    assert hub.continuity.recent_session_summaries[0]['summary'] == 'Session 3'
