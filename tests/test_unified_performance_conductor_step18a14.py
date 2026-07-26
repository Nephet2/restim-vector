from restim_vector.performance_conductor import PerformanceSource, UnifiedPerformanceState, MIXED_SOURCE_SCENARIOS
from restim_vector.app import HOWL_ADAPTER_HTML


def test_performance_source_normalises_transport_and_position():
    source = PerformanceSource(source_type="funscript", title="Test", mode="score", position_seconds=-3, transport_state="nonsense")
    data = source.to_dict()
    assert data["position_seconds"] == 0.0
    assert data["transport_state"] == "stopped"


def test_unified_state_contains_return_target_and_transition():
    state = UnifiedPerformanceState(active=PerformanceSource(source_type="generator", title="Wave", mode="generator"), return_target=PerformanceSource(source_type="hwl", title="Score", mode="score", position_seconds=12.5), transition_count=3, last_transition={"to_mode":"generator"})
    data = state.to_dict()
    assert data["active"]["source_type"] == "generator"
    assert data["return_target"]["title"] == "Score"
    assert data["transition_count"] == 3


def test_mixed_source_commissioning_matrix_is_complete():
    ids = {x["id"] for x in MIXED_SOURCE_SCENARIOS}
    assert {"funscript-generator-return", "hwl-generator-return", "transformed-generator-return", "generator-new-hwl", "video-clock-funscript", "paused-preservation", "large-file-handover"} <= ids


def test_howl_page_shows_unified_performance_state():
    for token in ("Unified performance conductor", "performanceActive", "performanceClock", "performanceReturn", "performanceTransform"):
        assert token in HOWL_ADAPTER_HTML
