import asyncio
from restim_vector.app import ControlPanelServer, ControlState


class DummyNative:
    def __init__(self):
        self.clock_mode = "video"
        self.position_s = 123.45
        self.duration_s = 600.0
        self.player_state = "playing"
        self.clock_locked = True
        self.last_clock_at = 10.0
        self.detail = "Clock locked"
        self.actions = [(0.0, 0.5), (600.0, 0.5)]
        self.update_result = 0.87

    def load(self, path):
        return None

    def update(self, now, path):
        self.last_clock_at = now
        return self.update_result


class DummyRequest:
    pass


def make_server(native):
    state = ControlState()
    server = ControlPanelServer(state, None, None, None, None, "127.0.0.1", 8765, native=native)
    server.session_hub.session.funscript_path = "dummy.funscript"
    return server


def test_session_clock_uses_seconds_not_t0(monkeypatch):
    native = DummyNative()
    server = make_server(native)
    monkeypatch.setattr("restim_vector.app.time.perf_counter", lambda: 10.0)
    response = asyncio.run(server.session_clock_get(DummyRequest()))
    assert response.status == 200
    import json
    payload = json.loads(response.text)
    assert payload["position_seconds"] == 123.45
    assert payload["position_seconds"] != native.update_result
    assert payload["clock_source"] == "mpc-hc-server"
    assert payload["clock_authoritative"] is True
