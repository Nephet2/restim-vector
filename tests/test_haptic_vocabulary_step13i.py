from restim_vector.app import ControlState

def test_step13i_defaults_are_start_and_length():
    state = ControlState()
    assert state.path_min_deg == 0
    assert state.path_max_deg == 240

def test_step13i_allows_full_directed_arc_length():
    state = ControlState(path_min_deg=120, path_max_deg=360)
    assert state.path_min_deg == 120
    assert state.path_max_deg == 360
