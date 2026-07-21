from restim_vector import app


def test_live_page_supports_volume_ramp_proposals():
    page = app.GWENDOLYN_LIVE_HTML
    assert "propose_volume_ramp" in page
    assert "amountPercent" in page
    assert "durationSeconds" in page
    assert 'action:"volume_ramp"' in page


def test_live_page_supports_quiet_presence():
    page = app.GWENDOLYN_LIVE_HTML
    assert "set_quiet_presence" in page
    assert 'id="quietState"' in page
    assert "Quiet presence" in page


def test_volume_ramp_is_not_a_fixed_texture_action():
    assert "volume_ramp" not in app.GWENDOLYN_TEXTURE_LABELS


def test_realtime_prompt_rejects_capability_false_positive():
    source = open(app.__file__, encoding="utf-8").read()
    assert "statements about capability" in source
    assert "must not change anything" in source


def test_realtime_prompt_defines_quiet_behaviour():
    source = open(app.__file__, encoding="utf-8").read()
    assert "Never announce" in source
    assert "do not respond to praise" in source


def test_existing_transition_engine_is_used():
    source = open(app.__file__, encoding="utf-8").read()
    assert "set_companion_volume_target(self.state, target, duration, now)" in source
    assert "update_companion_volume_ceiling(self.state, now)" in source
