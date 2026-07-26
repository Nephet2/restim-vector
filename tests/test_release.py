import asyncio
import io
from contextlib import redirect_stdout
from pathlib import Path

import pytest

from restim_vector.app import (
    VERSION, DISPLAY_VERSION, CONTROL_PANEL_HTML, ControlState, ConsoleReporter, LiveTarget,
    SlewLimiter, LatestState, set_channel_range, shift_channel_range,
    format_tcode, parse_args, set_companion_volume_target, update_companion_volume_ceiling,
    build_openai_companion_request, extract_openai_output_text, parse_openai_companion_proposal,
    start_p0_throughput_measurement, update_p0_generated_diagnostic, update_p0_sent_diagnostic,
    reset_p0_waveform_capture, append_p0_waveform_capture, stop_p0_waveform_capture,
)

ROOT = Path(__file__).parents[1]
SOURCE = ROOT / "src" / "restim_vector" / "app.py"
TEXT = SOURCE.read_text(encoding="utf-8")


def test_release_identity_is_centralised():
    assert VERSION == "0.1.0rc1+18c1"
    assert DISPLAY_VERSION == "0.1.0 RC1x · Step 17A7D.2 + Unified Clock + Core Mapping Lab + Howl Funscript Playback Step 18A4 + Step 18A7C.1 HWL Stop and Responsive Controls + Step 18A8 Curated Challenge Sessions + Step 18A9 Persona Profiles + Step 18A10 Howl Transformation Library + Step 18A13 Howl Scene Conductor and Commissioning Log + Step 18A13.3 Authoritative Clock Alignment on Source Load + Step 18A14 Unified Performance Conductor + Step 18B1.3 Progressive Disclosure and Source Workspace + Step 18B2A Welcome and Guided Quick Start + Step 18B2B Workspace Simplification and Single-Instance Navigation + Step 18C1 Gwendolyn–Howl Capability Contract"
    assert "0.1.0 RC1x" in CONTROL_PANEL_HTML
    assert "Milestone" not in CONTROL_PANEL_HTML


def test_logging_is_opt_in():
    assert ControlState().logging_enabled is False
    assert 'id="loggingEnabled" type="checkbox">' in CONTROL_PANEL_HTML
    assert 'id="loggingEnabled" type="checkbox" checked' not in CONTROL_PANEL_HTML


def test_obsolete_min_all_removed():
    assert "/api/min-all" not in TEXT
    assert "def min_all_ranges" not in TEXT


@pytest.mark.parametrize("channel", ["volume", "carrier_frequency", "pulse_frequency", "pulse_width", "rise_time"])
def test_all_ranges_can_shift_without_changing_width(channel):
    state = ControlState()
    before = (getattr(state, f"{channel}_min_pct"), getattr(state, f"{channel}_max_pct"))
    after = shift_channel_range(state, channel, 1)
    assert after[1] - after[0] == before[1] - before[0]


def test_range_clamps_to_zero_and_hundred():
    state = ControlState()
    assert set_channel_range(state, "volume", -50, 150) == (0, 100)


def test_slew_limiter_caps_step_rate():
    limiter = SlewLimiter(rate_per_second=0.2, initial=0.0)
    limiter.reset(0.0, 10.0)
    assert limiter.step(10.5, 1.0) == pytest.approx(0.1)


def test_tcode_contains_geometry_and_only_enabled_axes():
    cmd = format_tcode(
        alpha=0.5, beta=0.5, volume=0.4, pulse_frequency=0.6,
        carrier_frequency=None, pulse_width=0.2, rise_time=None, interval_ms=40,
    )
    assert "L04999I40" in cmd and "L14999I40" in cmd
    assert "V03999I40" in cmd and "P05999I40" in cmd and "P11999I40" in cmd
    assert "C0" not in cmd and "P3" not in cmd and "P2" not in cmd


def test_console_activity_debounce():
    reporter = ConsoleReporter(activity_confirm_seconds=0.4, inactivity_seconds=2.0)
    out = io.StringIO()
    with redirect_stdout(out):
        reporter.update_activity(now=10.0, mfp_connected=True, command_count=1, last_received_at=10.0, neutral_latched=False)
        reporter.update_activity(now=10.5, mfp_connected=True, command_count=2, last_received_at=10.45, neutral_latched=False)
        reporter.update_activity(now=11.9, mfp_connected=True, command_count=2, last_received_at=10.45, neutral_latched=False)
    assert reporter.activity_active
    assert out.getvalue().count("Script input detected. Output active.") == 1
    assert "inactive" not in out.getvalue()


def test_long_gap_reports_inactive_once():
    reporter = ConsoleReporter(activity_confirm_seconds=0.4, inactivity_seconds=2.0)
    out = io.StringIO()
    with redirect_stdout(out):
        reporter.update_activity(now=10.0, mfp_connected=True, command_count=1, last_received_at=10.0, neutral_latched=False)
        reporter.update_activity(now=10.5, mfp_connected=True, command_count=2, last_received_at=10.45, neutral_latched=False)
        reporter.update_activity(now=12.6, mfp_connected=True, command_count=2, last_received_at=10.45, neutral_latched=False)
        reporter.update_activity(now=12.7, mfp_connected=True, command_count=2, last_received_at=10.45, neutral_latched=False)
    assert out.getvalue().count("Script input inactive. Waiting for playback...") == 1


def test_safe_exit_and_hold_to_trim_present():
    assert "Hold to exit safely" in CONTROL_PANEL_HTML
    assert "/api/safe-exit" in CONTROL_PANEL_HTML
    assert "pointerdown" in CONTROL_PANEL_HTML
    assert "400" in CONTROL_PANEL_HTML


def test_loopback_defaults_present():
    assert 'default="127.0.0.1"' in TEXT


def test_p2_is_deliberately_absent():
    assert "P2" not in format_tcode(0.5, 0.5, 0.4, 40, 0.6, 0.7, 0.2, 0.3)


def test_pyinstaller_spec_uses_root_relative_absolute_paths():
    spec = (ROOT / "packaging" / "ReStimVector.spec").read_text(encoding="utf-8")
    assert "ROOT = Path(SPECPATH).resolve().parent" in spec
    assert 'ENTRY = ROOT / "packaging" / "restim_vector_entry.py"' in spec
    assert "pathex=[str(SRC), str(ROOT)]" in spec


def test_windows_build_copies_release_documents():
    script = (ROOT / "build_windows.bat").read_text(encoding="utf-8")
    assert "python -m PyInstaller" in script
    assert "QUICK_START.md" in script
    assert "THIRD_PARTY_NOTICES.txt" in script
    assert "dist\\ReStimVector\\ReStimVector.exe" in script


def test_source_cli_remains_safe_by_default(monkeypatch):
    monkeypatch.delattr("sys.frozen", raising=False)
    args = parse_args([])
    assert args.live is False
    assert args.open_browser is False


def test_packaged_executable_defaults_to_live_and_browser(monkeypatch):
    monkeypatch.setattr("sys.frozen", True, raising=False)
    args = parse_args([])
    assert args.live is True
    assert args.open_browser is True


def test_packaged_defaults_can_be_overridden(monkeypatch):
    monkeypatch.setattr("sys.frozen", True, raising=False)
    args = parse_args(["--no-live", "--no-open-browser"])
    assert args.live is False
    assert args.open_browser is False


def test_boolean_optional_flags_are_registered_once():
    """Argparse must generate --no-* aliases itself without duplicate option strings."""
    from restim_vector.app import parse_args
    args = parse_args(["--no-live", "--no-open-browser"])
    assert args.live is False
    assert args.open_browser is False
    args = parse_args(["--live", "--open-browser"])
    assert args.live is True
    assert args.open_browser is True


def test_reconnect_manager_is_present_and_retry_default():
    assert "class ReStimConnectionManager" in TEXT
    assert "ReStim disconnected — retrying" in TEXT
    assert parse_args(["--restim-retry-seconds", "7"]).restim_retry_seconds == 7.0


def test_control_panel_stays_available_while_restim_is_missing():
    # Servers are started before the connection manager and stopped only at final shutdown.
    assert TEXT.index("await control_server.start()") < TEXT.index("manager_task = asyncio.create_task(manager.run())")
    assert TEXT.index("await control_server.stop()") > TEXT.index("await manager.stop()")


def test_sender_tolerates_disconnected_manager():
    assert "if not sent:" in TEXT
    assert "continue" in TEXT[TEXT.index("if not sent:"):TEXT.index("if not sent:")+180]


def test_package_version_matches_app():
    import restim_vector
    assert restim_vector.__version__ == VERSION


def test_package_version_is_pep440_valid():
    from packaging.version import Version
    Version("0.1.0rc1+rc1t")


def test_install_script_checks_pip_failures():
    text = Path("install_source.bat").read_text(encoding="utf-8")
    assert text.count("if errorlevel 1 goto :error") >= 4
    assert "installed successfully" in text


def test_companion_volume_target_transitions_below_operator_ceiling():
    state = ControlState(volume_min_pct=40, volume_max_pct=80)
    set_companion_volume_target(state, 60, 10, now=100.0)
    assert update_companion_volume_ceiling(state, 105.0) == pytest.approx(70.0)
    assert update_companion_volume_ceiling(state, 110.0) == pytest.approx(60.0)
    assert state.companion_volume_transition_active is False


def test_companion_volume_target_rejects_outside_operator_range():
    state = ControlState(volume_min_pct=40, volume_max_pct=80)
    with pytest.raises(ValueError, match="operator Volume range"):
        set_companion_volume_target(state, 81, 5, now=100.0)
    with pytest.raises(ValueError, match="operator Volume range"):
        set_companion_volume_target(state, 39, 5, now=100.0)


def test_companion_transition_time_is_bounded():
    state = ControlState()
    with pytest.raises(ValueError, match="between 0 and 300"):
        set_companion_volume_target(state, 60, 301, now=100.0)


def test_operator_range_remains_authoritative_during_transition():
    state = ControlState(volume_min_pct=40, volume_max_pct=100)
    set_companion_volume_target(state, 90, 10, now=100.0)
    state.volume_max_pct = 70
    assert update_companion_volume_ceiling(state, 105.0) <= 70


def test_companion_api_routes_and_no_resume_route():
    assert "/api/companion/state" in TEXT
    assert "/api/companion/volume-target" in TEXT
    assert "/api/companion/hard-neutral" in TEXT
    assert "c.volume.operator_max_percent" in TEXT
    assert "v.operator_min_percent" in TEXT
    assert "v.operator_max_percent" in TEXT
    assert "v.live_percent" in TEXT
    assert "/api/companion/resume" not in TEXT
    assert '"type": "COMPANION"' in TEXT


def test_companion_observability_fields_are_exposed():
    assert '"transition_progress_percent"' in TEXT
    assert '"last_companion_action_at"' in TEXT
    assert '"companion_action_log"' in TEXT
    assert 'id="companionProgress"' in CONTROL_PANEL_HTML
    assert 'id="companionMeta"' in CONTROL_PANEL_HTML


def test_companion_action_history_is_bounded():
    from restim_vector.app import record_companion_action
    state = ControlState()
    for index in range(20):
        record_companion_action(state, f"ACTION_{index}", now=float(index))
    assert len(state.companion_action_log) == 12
    assert state.companion_action_log[0]["action"] == "ACTION_8"
    assert state.companion_last_action == "ACTION_19"
    assert state.companion_last_action_at


def test_companion_hard_neutral_has_explicit_confirmation_and_logging():
    assert "local Resume required" in TEXT
    assert '"event": "HARD_NEUTRAL"' in TEXT
    assert "Resume is available only from the local operator control" in TEXT


def test_command_line_companion_client_is_present():
    client = (ROOT / "tools" / "companion_test_client.py").read_text(encoding="utf-8")
    assert "/api/companion/state" in client
    assert "/api/companion/volume-target" in client
    assert "/api/companion/hard-neutral" in client


def test_companion_progress_bar_is_explicitly_labelled():
    assert 'id="companionProgressLabel"' in TEXT
    assert 'Transition progress — ready' in TEXT
    assert 'Transition progress — ${progress.toFixed(0)}%' in TEXT
    assert 'Transition complete — ${progress.toFixed(0)}%' in TEXT
    assert 'role="progressbar"' in TEXT
    assert 'aria-valuenow' in TEXT


def test_g02_text_director_interprets_bounded_phrases():
    from restim_vector.app import interpret_companion_text
    state = ControlState(volume_min_pct=40, volume_max_pct=80, companion_volume_ceiling_pct=60, companion_volume_target_pct=60)
    action = interpret_companion_text(state, "make it gentler")
    assert action["kind"] == "volume_target"
    assert action["target_percent"] == pytest.approx(50)
    action = interpret_companion_text(state, "set volume to 65% over 12 seconds")
    assert action["target_percent"] == pytest.approx(65)
    assert action["transition_seconds"] == pytest.approx(12)
    assert interpret_companion_text(state, "hard neutral")["kind"] == "hard_neutral"


def test_g02_text_director_rejects_unsupported_and_out_of_range():
    from restim_vector.app import interpret_companion_text
    state = ControlState(volume_min_pct=40, volume_max_pct=80)
    with pytest.raises(ValueError, match="Unsupported instruction"):
        interpret_companion_text(state, "compose a symphony")
    with pytest.raises(ValueError, match="outside the operator Volume range"):
        interpret_companion_text(state, "set volume to 95%")


def test_g02_text_director_requires_preview_before_execute():
    assert "/api/companion/interpret" in TEXT
    assert 'id="directorText"' in CONTROL_PANEL_HTML
    assert 'id="directorInterpret"' in CONTROL_PANEL_HTML
    assert 'id="directorExecute"' in CONTROL_PANEL_HTML
    assert 'Nothing has been executed' in TEXT
    assert 'directorExecute.disabled=true' in TEXT


def test_g02_step2_language_intensity_and_exact_deltas():
    from restim_vector.app import interpret_companion_text
    state = ControlState(volume_min_pct=40, volume_max_pct=100, companion_volume_ceiling_pct=70, companion_volume_target_pct=70)
    assert interpret_companion_text(state, "a little gentler")["target_percent"] == pytest.approx(65)
    assert interpret_companion_text(state, "much gentler")["target_percent"] == pytest.approx(50)
    assert interpret_companion_text(state, "a little stronger")["target_percent"] == pytest.approx(75)
    much = interpret_companion_text(state, "much stronger")
    assert much["target_percent"] == pytest.approx(90)
    assert much["transition_seconds"] == pytest.approx(10)
    assert interpret_companion_text(state, "increase by 5%")["target_percent"] == pytest.approx(75)
    assert interpret_companion_text(state, "decrease by 7 points")["target_percent"] == pytest.approx(63)


def test_g02_step2_examples_are_outside_empty_input():
    assert 'id="directorText" type="text" aria-label="Companion instruction"' in CONTROL_PANEL_HTML
    assert 'placeholder="Try: make it gentler"' not in CONTROL_PANEL_HTML
    assert 'class="director-examples"' in CONTROL_PANEL_HTML
    assert 'Examples: a little gentler' in CONTROL_PANEL_HTML


def test_g02_step3_ai_proposal_validator_accepts_only_approved_contract():
    from restim_vector.app import validate_ai_companion_proposal
    state = ControlState(volume_min_pct=40, volume_max_pct=80)
    action = validate_ai_companion_proposal(state, {
        "action": "set_volume_target", "target_percent": 72,
        "transition_seconds": 15, "explanation": "Reduce gradually."
    })
    assert action["kind"] == "volume_target"
    assert action["target_percent"] == pytest.approx(72)
    assert validate_ai_companion_proposal(state, {"action": "hard_neutral"})["kind"] == "hard_neutral"


def test_g02_step3_ai_proposal_validator_rejects_forbidden_or_malformed_actions():
    from restim_vector.app import validate_ai_companion_proposal
    state = ControlState(volume_min_pct=40, volume_max_pct=80)
    for proposal in (
        {"action": "raw_tcode", "value": "L0999"},
        {"action": "resume_output"},
        {"action": "set_volume_target", "target_percent": 150, "transition_seconds": 5},
        {"action": "set_volume_target", "target_percent": 60},
    ):
        with pytest.raises(ValueError):
            validate_ai_companion_proposal(state, proposal)


def test_g02_step3_proposal_panel_requires_validation_before_execution():
    assert "/api/companion/proposal/validate" in TEXT
    assert 'id="proposalJson"' in CONTROL_PANEL_HTML
    assert 'id="proposalValidate"' in CONTROL_PANEL_HTML
    assert 'id="proposalExecute" disabled' in CONTROL_PANEL_HTML
    assert "Nothing has been executed" in TEXT
    assert "Raw T-Code and Resume are forbidden" in CONTROL_PANEL_HTML


def test_live_ai_panel_and_routes_are_present():
    assert "Gwendolyn live AI proposal" in CONTROL_PANEL_HTML
    assert "/api/companion/ai/status" in TEXT
    assert "/api/companion/ai/propose" in TEXT
    assert "Execute validated AI proposal" in CONTROL_PANEL_HTML


def test_openai_request_is_strict_proposal_only_and_not_stored():
    state = ControlState()
    state.volume_min_pct = 40
    state.volume_max_pct = 80
    request = build_openai_companion_request(state, "ease it back a little", "gpt-5-mini")
    assert request["model"] == "gpt-5-mini"
    assert request["store"] is False
    fmt = request["text"]["format"]
    assert fmt["type"] == "json_schema"
    assert fmt["strict"] is True
    assert fmt["schema"]["additionalProperties"] is False
    prompt = request["input"][0]["content"]
    assert "never generate raw T-Code" in prompt
    assert "Use hard_neutral only" in prompt


def test_openai_request_rejects_blank_or_oversized_instruction():
    state = ControlState()
    with pytest.raises(ValueError, match="Enter an instruction"):
        build_openai_companion_request(state, "", "gpt-5-mini")
    with pytest.raises(ValueError, match="maximum 500"):
        build_openai_companion_request(state, "x" * 501, "gpt-5-mini")


def test_openai_response_parser_handles_responses_output_shape():
    proposal_text = '{"action":"set_volume_target","target_percent":65,"transition_seconds":8,"explanation":"Ease back."}'
    payload = {"output": [{"type": "message", "content": [{"type": "output_text", "text": proposal_text}]}]}
    assert extract_openai_output_text(payload) == proposal_text
    proposal = parse_openai_companion_proposal(payload)
    assert proposal["action"] == "set_volume_target"
    assert proposal["target_percent"] == 65


def test_api_key_is_never_embedded_in_source_or_html():
    assert "sk-" not in TEXT
    assert "Authorization: Bearer" not in CONTROL_PANEL_HTML


def test_live_ai_duplicate_submission_guard_present():
    assert "let aiRequestInFlight=false" in TEXT
    assert "if(aiRequestInFlight)return" in TEXT
    assert 'aiPropose.textContent="Asking…"' in TEXT


def test_live_ai_transient_retry_is_bounded_to_one_retry():
    assert "for attempt in range(2)" in TEXT
    assert "response.status == 429 or response.status >= 500" in TEXT
    assert "await asyncio.sleep(1.0)" in TEXT


def test_live_ai_reports_latency_and_retry_metadata():
    assert '"latency_ms": latency_ms' in TEXT
    assert '"retry_count": retry_count' in TEXT
    assert "AI_PROPOSAL_VALIDATED" in TEXT


def test_g03_push_to_talk_ui_is_transcription_only():
    assert 'id="voiceHold"' in CONTROL_PANEL_HTML
    assert 'Hold to speak' in CONTROL_PANEL_HTML
    assert 'Voice only fills the editable instruction box' in CONTROL_PANEL_HTML
    assert '/api/companion/ai/transcribe' in TEXT
    assert 'aiText.value=data.text' in TEXT
    assert 'Voice transcript inserted. Review or edit it' in TEXT
    assert 'aiPropose.onclick' in TEXT


def test_g03_voice_capture_has_permission_duration_and_duplicate_guards():
    assert 'navigator.mediaDevices?.getUserMedia' in TEXT
    assert 'Microphone permission denied' in TEXT
    assert 'Recording · ${seconds.toFixed(1)} s' in TEXT
    assert 'if(seconds>=30)endVoice()' in TEXT
    assert 'if(voiceBusy||voiceRecorder)return' in TEXT
    assert 'voiceHold.textContent="Transcribing…"' in TEXT


def test_g03_audio_is_bounded_and_not_persisted():
    assert '10 * 1024 * 1024' in TEXT
    assert '"audio_saved": False' in TEXT
    assert 'gpt-4o-mini-transcribe' in TEXT
    assert 'https://api.openai.com/v1/audio/transcriptions' in TEXT
    assert 'No speech was recognised' in TEXT


def test_p0_throughput_measurement_records_first_change_and_target_time():
    state = ControlState()
    state.pulse_frequency_transmitted = 0.50
    start_p0_throughput_measurement(state, now=10.0)
    update_p0_generated_diagnostic(state, 0.70, now=10.01)
    update_p0_sent_diagnostic(state, 0.52, now=10.10)
    assert state.p0_diag_first_change_ms == pytest.approx(100.0)
    assert state.p0_diag_tracking is True
    update_p0_sent_diagnostic(state, 0.70, now=11.0)
    assert state.p0_diag_time_to_target_ms == pytest.approx(1000.0)
    assert state.p0_diag_effective_rate_pct_per_s == pytest.approx(20.0)
    assert state.p0_diag_tracking is False


def test_p0_throughput_diagnostic_does_not_change_signal_values():
    state = ControlState()
    state.pulse_frequency_target = 0.61
    state.pulse_frequency_transmitted = 0.57
    start_p0_throughput_measurement(state, now=5.0)
    assert state.pulse_frequency_target == pytest.approx(0.61)
    assert state.pulse_frequency_transmitted == pytest.approx(0.57)


def test_p0_throughput_ui_and_sender_instrumentation_present():
    assert "P0 throughput state" in CONTROL_PANEL_HTML
    assert "P0 start / requested / sent" in CONTROL_PANEL_HTML
    assert "P0 first change / target" in CONTROL_PANEL_HTML
    assert "update_p0_sent_diagnostic(control_state, p0_to_send, finished)" in TEXT


def test_p0_default_is_proven_stable_100_percent_per_second():
    assert ControlState().p0_slew_pct_per_s == pytest.approx(100.0)


def test_p0_immediate_mode_removed_from_operator_ui():
    assert 'Immediate — transport limited' not in CONTROL_PANEL_HTML
    assert '<option value="100">100 %/s — recommended</option>' in CONTROL_PANEL_HTML


def test_p0_api_guard_caps_configurable_rate_at_100():
    assert 'rate > 100.0' in TEXT
    assert 'between 1 and 100 percentage points per second' in TEXT


def test_p0_waveform_capture_records_raw_sent_and_error():
    state = ControlState()
    reset_p0_waveform_capture(state, now=10.0)
    append_p0_waveform_capture(state, 10.04, 0.70, 0.66)
    append_p0_waveform_capture(state, 10.08, 0.40, 0.50)
    assert state.p0_capture_sample_count == 2
    assert state.p0_capture_raw_min_pct == pytest.approx(40.0)
    assert state.p0_capture_raw_max_pct == pytest.approx(70.0)
    assert state.p0_capture_sent_min_pct == pytest.approx(50.0)
    assert state.p0_capture_sent_max_pct == pytest.approx(66.0)
    assert state.p0_capture_max_error_pct == pytest.approx(10.0)
    assert state.p0_capture_rmse_pct == pytest.approx((58.0) ** 0.5)


def test_p0_waveform_capture_is_not_returned_in_status_payload():
    state = ControlState()
    reset_p0_waveform_capture(state, now=1.0)
    append_p0_waveform_capture(state, 1.04, 0.7, 0.6)
    public = state.public_dict()
    assert "p0_capture_samples" not in public
    assert public["p0_capture_sample_count"] == 1


def test_p0_waveform_capture_ui_and_csv_endpoint_present():
    assert "P0 waveform fidelity capture" in CONTROL_PANEL_HTML
    assert "Start 30 s capture" in CONTROL_PANEL_HTML
    assert "/api/p0-capture.csv" in TEXT
    assert "raw_generated_pct,transmitted_pct,tracking_error_pct" in TEXT


def test_p0_waveform_capture_stops_at_duration_limit():
    state = ControlState(p0_capture_duration_limit_s=1.0)
    reset_p0_waveform_capture(state, now=5.0)
    append_p0_waveform_capture(state, 6.1, 0.5, 0.5)
    assert state.p0_capture_active is False
    assert "Automatic limit reached" in state.p0_capture_status


def test_live_target_estimates_script_time_from_command_durations():
    target = LiveTarget()
    target.reset_script_timeline()
    target.set_target(0.8, 1000, 10.0)
    assert 0.49 <= target.estimated_script_time_s(10.5) <= 0.51
    target.set_target(0.2, 500, 11.0)
    assert 1.24 <= target.estimated_script_time_s(11.25) <= 1.26


def test_p0_capture_includes_alignment_and_generation_components():
    state = ControlState()
    reset_p0_waveform_capture(state, now=2.0)
    append_p0_waveform_capture(
        state, 2.02, 0.7, 0.69, script_time_s=42.5, command_count=123,
        l0=0.75, normalised_speed=0.8, shaped_activity=0.65, slow_activity=0.55,
    )
    row = state.p0_capture_samples[0]
    assert row["estimated_script_time_s"] == 42.5
    assert row["mfp_command_count"] == 123
    assert row["p0_shaped_activity"] == 0.65
    assert row["p0_slow_activity"] == 0.55


def test_p0_release_damping_options_are_exposed():
    assert 'id="p0Release"' in CONTROL_PANEL_HTML
    for value in ('1.50', '0.75', '0.30', '0.10'):
        assert f'value="{value}"' in CONTROL_PANEL_HTML
    assert '/api/p0-release' in TEXT


def test_p0_candidate_bank_release_can_be_changed_without_resetting_level():
    from restim_vector.app import P0CandidateBank
    bank = P0CandidateBank()
    bank.slow_release.value = 0.6
    bank.set_release(0.30, now=10.0)
    assert bank.release_s == pytest.approx(0.30)
    assert bank.slow_release.release_s == pytest.approx(0.30)
    assert bank.slow_release.value == pytest.approx(0.6)
    with pytest.raises(ValueError):
        bank.set_release(0.20, now=11.0)


def test_capture_reports_limiter_intervention_rate():
    state = ControlState()
    reset_p0_waveform_capture(state, now=1.0)
    append_p0_waveform_capture(state, 1.02, 0.70, 0.70)
    append_p0_waveform_capture(state, 1.04, 0.70, 0.69)
    assert state.p0_capture_limiter_interventions == 1
    assert state.p0_capture_limiter_intervention_pct == pytest.approx(50.0)


def test_p0_release_defaults_to_recommended_point_one_seconds():
    state = ControlState()
    assert state.p0_release_s == pytest.approx(0.10)
    from restim_vector.app import P0CandidateBank
    assert P0CandidateBank().release_s == pytest.approx(0.10)
    assert '0.10 s — recommended' in CONTROL_PANEL_HTML


def test_c0_response_test_controls_and_api_are_exposed():
    assert 'id="c0SlewRate"' in CONTROL_PANEL_HTML
    assert '/api/c0-slew' in TEXT
    assert 'C0 throughput state' in CONTROL_PANEL_HTML


def test_c0_throughput_diagnostic_completes():
    from restim_vector.app import (
        start_c0_throughput_measurement,
        update_c0_generated_diagnostic,
        update_c0_sent_diagnostic,
    )
    state = ControlState()
    state.carrier_frequency_transmitted = 0.4
    state.carrier_frequency_target = 0.4
    start_c0_throughput_measurement(state, now=1.0)
    update_c0_generated_diagnostic(state, 0.6, now=1.01)
    update_c0_sent_diagnostic(state, 0.41, now=1.02)
    update_c0_sent_diagnostic(state, 0.60, now=2.0)
    assert state.c0_diag_first_change_ms == pytest.approx(20.0)
    assert state.c0_diag_time_to_target_ms == pytest.approx(1000.0)
    assert state.c0_diag_effective_rate_pct_per_s == pytest.approx(20.0)


def test_selector_pending_state_prevents_status_refresh_overwrite():
    from restim_vector.app import CONTROL_PANEL_HTML
    assert 'selectorPending={p0Slew:null,c0Slew:null,p0Release:null,p1Slew:null,p3Slew:null}' in CONTROL_PANEL_HTML
    assert 'selectorPending.c0Slew===null&&!selectorApplying.c0Slew' in CONTROL_PANEL_HTML
    assert 'selectorPending.p0Slew===null&&!selectorApplying.p0Slew' in CONTROL_PANEL_HTML
    assert 'selectorPending.p0Release===null&&!selectorApplying.p0Release' in CONTROL_PANEL_HTML


def test_selector_apply_captures_pending_value_and_blocks_duplicates():
    from restim_vector.app import CONTROL_PANEL_HTML
    assert 'const selectedText=selectorPending.c0Slew??c0SlewRate.value' in CONTROL_PANEL_HTML
    assert 'const selectedText=selectorPending.p0Slew??p0SlewRate.value' in CONTROL_PANEL_HTML
    assert 'const selectedText=selectorPending.p0Release??p0Release.value' in CONTROL_PANEL_HTML
    assert 'if(selectorApplying.c0Slew)return' in CONTROL_PANEL_HTML
    assert 'if(selectorApplying.p0Slew)return' in CONTROL_PANEL_HTML
    assert 'if(selectorApplying.p0Release)return' in CONTROL_PANEL_HTML


def test_p1_capture_handlers_and_recommended_default():
    from restim_vector.app import CONTROL_PANEL_HTML, ControlState
    assert 'p1CaptureStart.onclick' in CONTROL_PANEL_HTML
    assert 'p1CaptureStop.onclick' in CONTROL_PANEL_HTML
    assert 'p1Slew:null' in CONTROL_PANEL_HTML
    assert '100 %/s — recommended' in CONTROL_PANEL_HTML
    assert ControlState().p1_slew_pct_per_s == 100.0


def test_p3_response_audit_and_live_range_meters():
    from restim_vector.app import CONTROL_PANEL_HTML, ControlState
    assert 'P3 response test' in CONTROL_PANEL_HTML
    assert '/api/p3-slew' in CONTROL_PANEL_HTML
    assert 'p3Slew:null' in CONTROL_PANEL_HTML
    assert 'selectorPending.p3Slew===null&&!selectorApplying.p3Slew' in CONTROL_PANEL_HTML
    assert 'class="live-meter"' in CONTROL_PANEL_HTML
    assert 'function livePercentFor' in CONTROL_PANEL_HTML
    assert ControlState().p3_slew_pct_per_s == 100.0


def test_operator_ranges_scale_activity_instead_of_clipping():
    from restim_vector.app import map_candidate_to_range
    assert map_candidate_to_range(0.0, 40, 60) == pytest.approx(0.40)
    assert map_candidate_to_range(0.5, 40, 60) == pytest.approx(0.50)
    assert map_candidate_to_range(1.0, 40, 60) == pytest.approx(0.60)
    assert map_candidate_to_range(0.2, 55, 55) == pytest.approx(0.55)


def test_selected_axis_candidates_preserve_variability_inside_narrow_range():
    from restim_vector.app import P0CandidateBank, C0CandidateBank, P1P3CandidateBank
    p0 = P0CandidateBank(release_s=0.10)
    a = p0.generate(0.0, 0.5, 0.5, 0.0, 40, 60)["baseline_42_gain_30"]
    b = p0.generate(1.0, 1.0, 1.0, 1.0, 40, 60)["baseline_42_gain_30"]
    assert 0.40 <= a <= 0.60 and 0.40 <= b <= 0.60 and b > a

    c0 = C0CandidateBank()
    c_low = c0.generate(0.0, 0.5, 0.5, 0.5, 0.0, 20, 40)["hybrid_b_b59_g28_fast_drop"]
    c_high = c0.generate(2.0, 1.0, 1.0, 1.0, 1.0, 20, 40)["hybrid_b_b59_g28_fast_drop"]
    assert 0.20 <= c_low <= 0.40 and 0.20 <= c_high <= 0.40 and c_high > c_low

    bank = P1P3CandidateBank()
    low = bank.generate(0.0, 0.5, 0.5, 0.0, 10, 20, 30, 50)
    high = bank.generate(1.0, 1.0, 0.0, 1.0, 10, 20, 30, 50)
    assert 0.10 <= low["p1_cal_b04_g519"] <= 0.20
    assert 0.10 <= high["p1_cal_b04_g519"] <= 0.20
    assert high["p1_cal_b04_g519"] != low["p1_cal_b04_g519"]


def test_p3_recommended_default_is_visible():
    from restim_vector.app import CONTROL_PANEL_HTML
    assert 'P3 defaults to the tested 100%/s response.' in CONTROL_PANEL_HTML
    assert '<option value="100" selected>100 %/s — recommended</option>' in CONTROL_PANEL_HTML


def test_more_rumbly_lowers_carrier_and_pulse_ranges_without_touching_volume():
    import restim_vector.app as app
    state = app.ControlState()
    original_volume = (state.volume_min_pct, state.volume_max_pct)
    original_c0 = (state.carrier_frequency_min_pct, state.carrier_frequency_max_pct)
    original_p0 = (state.pulse_frequency_min_pct, state.pulse_frequency_max_pct)
    changes = app.apply_texture_scene(state, "more_rumbly")
    assert (state.volume_min_pct, state.volume_max_pct) == original_volume
    assert state.carrier_frequency_min_pct < original_c0[0]
    assert state.pulse_frequency_min_pct < original_p0[0]
    assert "carrier_frequency" in changes and "pulse_frequency" in changes


def test_lighter_reduces_only_volume_floor_not_ceiling():
    import restim_vector.app as app
    state = app.ControlState()
    original = (state.volume_min_pct, state.volume_max_pct)
    changes = app.apply_texture_scene(state, "lighter")
    assert state.volume_min_pct == max(0, original[0] - 10)
    assert state.volume_max_pct == original[1]
    assert changes["volume"]["bounds"] == {"minimum": -10}


def test_more_pronounced_raises_only_volume_floor_not_ceiling():
    import restim_vector.app as app
    state = app.ControlState()
    original = (state.volume_min_pct, state.volume_max_pct)
    app.apply_texture_scene(state, "more_pronounced")
    assert state.volume_min_pct == min(original[1], original[0] + 10)
    assert state.volume_max_pct == original[1]


def test_smoother_and_sharper_raise_carrier_frequency():
    import restim_vector.app as app
    for scene in ("smoother", "sharper"):
        state = app.ControlState()
        original = state.carrier_frequency_min_pct
        app.apply_texture_scene(state, scene)
        assert state.carrier_frequency_min_pct > original


def test_texture_baseline_restore_round_trip():
    import restim_vector.app as app
    state = app.ControlState()
    state.texture_baseline = app.capture_texture_ranges(state)
    state.texture_baseline_captured = True
    app.apply_texture_scene(state, "sharper")
    restored = app.restore_texture_baseline(state)
    assert restored == state.texture_baseline


def test_texture_range_shift_preserves_width_at_bounds():
    import restim_vector.app as app
    assert app.shift_range_pair(90, 100, 10) == (90, 100)
    assert app.shift_range_pair(0, 20, -10) == (0, 20)
