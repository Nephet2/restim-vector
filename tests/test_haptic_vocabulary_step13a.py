from restim_vector.app import axis_curve_multiplier, apply_axis_curve, DarlingMotionEngine


def test_axis_curves_are_attenuation_only():
    for profile in ("flat", "rising", "falling", "exponential_rise", "exponential_decay"):
        for x in (0.0, 0.25, 0.5, 0.75, 1.0):
            m = axis_curve_multiplier(profile, x)
            assert 0.0 <= m <= 1.0


def test_flat_curve_is_identity_above_minimum():
    assert apply_axis_curve(0.72, 0.40, "flat") == 0.72


def test_curve_preserves_operator_minimum():
    assert apply_axis_curve(0.40, 0.40, "exponential_rise") == 0.40
    assert apply_axis_curve(0.60, 0.40, "exponential_rise") >= 0.40


def test_circle_is_vector_geometry_not_darling_waveform():
    engine = DarlingMotionEngine()
    try:
        engine.apply_preset(waveform="circle")
    except ValueError:
        pass
    else:
        raise AssertionError("Circle must not be a Darling waveform")
