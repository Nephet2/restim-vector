from restim_vector.app import GWENDOLYN_LIVE_HTML, NativeFunscriptPlayer


def test_gwendolyn_discards_stale_context_and_respects_interludes():
    assert "Stale timeline context discarded" in GWENDOLYN_LIVE_HTML
    assert "Intentional no-action interlude" in GWENDOLYN_LIVE_HTML
    assert "Treat newer timeline updates as replacing older ones" in GWENDOLYN_LIVE_HTML


def test_native_player_exposes_phase_lock_diagnostics():
    player = NativeFunscriptPlayer()
    assert player.last_clock_error_ms == 0.0
    assert player.last_clock_snap is False
