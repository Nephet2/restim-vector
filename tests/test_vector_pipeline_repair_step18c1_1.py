from pathlib import Path

ROOT = Path(__file__).parents[1]
APP = (ROOT / 'src' / 'restim_vector' / 'app.py').read_text(encoding='utf-8')
HUB = (ROOT / 'src' / 'restim_vector' / 'session_hub.py').read_text(encoding='utf-8')


def test_removed_operating_mode_control_has_no_stale_browser_reference():
    assert 'operatingMode.onchange' not in APP
    assert 'document.activeElement!==operatingMode' not in APP


def test_manual_vector_generation_is_not_suppressed_by_old_howl_platform_selection():
    assert 'control_state.platform_output_suppressed = False' in APP
    assert 'if control_state.neutral_latched or darling_dry_run:' in APP
    assert 'or control_state.platform_output_suppressed' not in APP


def test_vector_page_reports_real_pipeline_state():
    assert 'id="pipelineStatus"' in APP
    assert '→ Vector → ReStim' in APP
    assert 'connected · waiting for active source' in APP


def test_explicit_restim_launch_restores_vector_platform():
    assert 'if key == "restim" and self.session.platform != "vector"' in HUB
    assert 'self.session.platform = "vector"' in HUB
    assert 'self._write_current_session()' in HUB


def test_restim_startup_message_is_source_aware():
    assert 'source_label = {"native": "Script Hub", "darling": "Darling", "mfp": "MFP"}' in APP
    assert 'pipeline ready' in APP
