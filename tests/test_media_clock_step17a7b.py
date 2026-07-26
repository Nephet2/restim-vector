import pytest

from restim_vector.media_clock import parse_mpc_hc_variables


def test_parses_old_mpc_hc_variables_page():
    html = '''<html><body>
    <p id="filepath">C:\\Media\\Example.mp4</p>
    <p id="statestring">Playing</p>
    <p id="positionstring">00:12:34.500</p>
    <p id="durationstring">01:03:18.000</p>
    <p id="playbackrate">1.0</p>
    </body></html>'''
    state = parse_mpc_hc_variables(html, "http://127.0.0.1:13579")
    assert state.media_path.endswith("Example.mp4")
    assert state.position_seconds == pytest.approx(754.5)
    assert state.duration_seconds == pytest.approx(3798.0)
    assert state.state == "playing"


def test_parses_numeric_state_and_seconds():
    html = '<span id="state">1</span><span id="position">12.25</span><span id="duration">100</span>'
    state = parse_mpc_hc_variables(html)
    assert state.state == "paused"
    assert state.position_seconds == pytest.approx(12.25)
    assert state.duration_seconds == pytest.approx(100)


def test_rejects_unrecognised_page():
    with pytest.raises(ValueError):
        parse_mpc_hc_variables('<html><body>Hello</body></html>')


def test_parses_mpc_hc_17_raw_millisecond_counters():
    html = """<html><body>
    <span id="filepath">D:\\Media\\La Luna 3.m4v</span>
    <span id="statestring">Playing</span>
    <span id="position">407047</span>
    <span id="duration">3694422</span>
    </body></html>"""
    state = parse_mpc_hc_variables(html)
    assert state.position_seconds == pytest.approx(407.047)
    assert state.duration_seconds == pytest.approx(3694.422)


def test_prefers_formatted_clock_over_raw_milliseconds():
    html = """<html><body>
    <span id="position">407047</span><span id="duration">3694422</span>
    <span id="positionstring">00:06:47.047</span>
    <span id="durationstring">01:01:34.422</span>
    </body></html>"""
    state = parse_mpc_hc_variables(html)
    assert state.position_seconds == pytest.approx(407.047)
    assert state.duration_seconds == pytest.approx(3694.422)
