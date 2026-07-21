# ReStim Vector Post-Audit Baseline

This source package consolidates the throughput and fidelity audit into a simplified operator-facing build.

## Proven defaults

- C0 Carrier Frequency final response: 100%/s
- P0 Pulse Frequency final response: 100%/s
- P0 internal release damping: 0.10 s
- P1 Pulse Width final response: 100%/s
- P3 Rise Time final response: 100%/s
- Operator min/max controls use true range scaling for V0, C0, P0, P1 and P3.
- Setting an axis minimum equal to its maximum intentionally holds that output at the selected value.

## Interface consolidation

- Temporary response-test selectors and waveform-capture panels are removed from the normal operator interface.
- Output ranges and Gwendolyn controls are collapsible.
- Live output meters remain beneath each operator range.
- Diagnostics remain available as a collapsed section.

The underlying audit instrumentation is retained dormant in the development source so it can be re-enabled for engineering work without complicating ordinary operation.
