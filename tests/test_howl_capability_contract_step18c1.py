from restim_vector.howl_capability_contract import build_howl_capability_contract, CONTRACT_VERSION


def sample_contract(**overrides):
    values = dict(
        performance_state={
            "active": {"source_type": "funscript", "title": "Test", "transport_state": "playing"},
            "return_target": {"source_type": "funscript", "title": "Test"},
        },
        howl_status={
            "player": {"playing": True, "position": 12.5, "duration": 100.0},
            "options": {"freq_range_min": 0.05, "freq_range_max": 0.5, "power_a_limit": 80, "power_b_limit": 70, "mute": False},
        },
        permissions={
            "howl_playback": "approved", "howl_mute": "approved", "howl_power": "approved",
            "howl_frequency": "approved", "howl_activity": "approved", "howl_funscript": "approved",
        },
        session_funscript_available=True,
        hwl_record_count=2,
        activities=[{"name": "alpha", "display_name": "Alpha"}],
    )
    values.update(overrides)
    return build_howl_capability_contract(**values)


def test_contract_exposes_live_state_and_commands():
    contract = sample_contract()
    assert contract["contract"] == "gwendolyn.howl"
    assert contract["contract_version"] == CONTRACT_VERSION
    assert contract["state"]["active_source"]["title"] == "Test"
    assert contract["state"]["frequency"] == {"minimum": 0.05, "maximum": 0.5}
    assert contract["commands"]["howl.transport.seek"]["available"] is True
    assert contract["commands"]["howl.source.return_to_score"]["available"] is True
    assert contract["commands"]["howl.frequency.lower.adjust_10_percent"]["executable_by_gwendolyn"] is True


def test_contract_reports_unavailable_sources_truthfully():
    contract = sample_contract(
        performance_state={"active": {"source_type": "generator", "title": "Alpha"}, "return_target": None},
        session_funscript_available=False,
        hwl_record_count=0,
        activities=[],
    )
    assert contract["commands"]["howl.transport.seek"]["available"] is False
    assert contract["commands"]["howl.source.return_to_score"]["available"] is False
    assert contract["commands"]["howl.source.load_vector_funscript"]["available"] is False
    assert contract["commands"]["howl.source.load_hwl"]["available"] is False
    assert contract["commands"]["howl.source.next_activity"]["available"] is False


def test_permissions_drive_executability_and_confirmation():
    permissions = {
        "howl_playback": "ask", "howl_mute": "manual", "howl_power": "approved",
        "howl_frequency": "approved", "howl_activity": "approved", "howl_funscript": "approved",
    }
    contract = sample_contract(permissions=permissions)
    play = contract["commands"]["howl.transport.play"]
    mute = contract["commands"]["howl.transport.mute"]
    assert play["requires_confirmation"] is True
    assert play["executable_by_gwendolyn"] is False
    assert mute["permission"] == "manual"
    assert mute["executable_by_gwendolyn"] is False


def test_transforms_are_explicitly_manual_only_in_first_contract():
    contract = sample_contract()
    assert contract["commands"]["howl.transform.preview"]["implementation"] == "manual_only"
    assert contract["commands"]["howl.transform.preview"]["executable_by_gwendolyn"] is False
