from restim_vector.app import advance_directed_ping_pong_phase


def run(values, multiplier):
    phase = 0.5
    last = None
    direction = 0
    outputs = []
    for value in values:
        phase, output, direction = advance_directed_ping_pong_phase(
            phase, last, direction, value, multiplier
        )
        outputs.append(output)
        last = value
    return outputs


def test_original_rate_reproduces_directed_source_traversal():
    source = [0.0, 0.25, 0.5, 0.75, 1.0, 0.75, 0.5, 0.25, 0.0]
    assert run(source, 1.0) == source


def test_double_rate_folds_only_at_true_endpoints():
    source = [0.0, 0.125, 0.25, 0.375, 0.5, 0.625, 0.75, 0.875, 1.0]
    output = run(source, 2.0)
    assert output == [0.0, 0.25, 0.5, 0.75, 1.0, 0.75, 0.5, 0.25, 0.0]
    # The midpoint is traversed, not treated as a reversal point.
    assert output[2] < output[3] < output[4]
    assert output[4] > output[5] > output[6]


def test_half_rate_stays_on_same_monotonic_arc_without_midpoint_reversal():
    source = [0.0, 0.25, 0.5, 0.75, 1.0]
    assert run(source, 0.5) == [0.0, 0.125, 0.25, 0.375, 0.5]


def test_descending_source_initialises_correct_ping_pong_branch():
    source = [1.0, 0.75, 0.5, 0.25, 0.0]
    assert run(source, 1.0) == source
