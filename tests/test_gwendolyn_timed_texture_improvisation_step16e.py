import asyncio
from types import SimpleNamespace
from restim_vector.app import ControlState, GWENDOLYN_LIVE_HTML, start_texture_improvisation, stop_texture_improvisation

def test_realtime_page_supports_timed_texture_proposal():
    assert "propose_texture_improvisation" in GWENDOLYN_LIVE_HTML
    assert "texture_improvisation" in GWENDOLYN_LIVE_HTML

def test_state_exposes_improvisation_telemetry():
    state=ControlState()
    data=state.public_dict()
    assert data["texture_improvisation_running"] is False
    assert data["texture_improvisation_status"] == "Stopped"

def test_improvisation_can_start_and_stop():
    async def run():
        async def stop_pattern(reason):
            return None
        server=SimpleNamespace(state=ControlState(), texture_improvisation_task=None, _stop_texture_pattern=stop_pattern)
        label,summary=await start_texture_improvisation(server,15,5,5,True,False)
        assert label == "Timed texture improvisation"
        assert server.state.texture_improvisation_running
        label2,summary2=await stop_texture_improvisation(server)
        assert label2 == "Stop texture improvisation"
        assert not server.state.texture_improvisation_running
    asyncio.run(run())
