# Technical Notes

## Architecture

`MFP L0 → ReStim Vector causal synthesis → T-Code WebSocket → ReStim → FOCStim`

The synthesis engine runs at 50 Hz. ReStim transport runs at 25 Hz using the latest complete state; superseded intermediate states are discarded.

## Synthetic MFP device schema

For compatibility, ReStim Vector advertises:

- Device name: `Handy (Restim Bridge)`
- Linear Position actuator, 100 steps, descriptor `Stroker`
- Scalar Vibrate actuator, 20 steps, descriptor `Vibrator`

Only L0 Position should be mapped by the operator.

## Axis mapping

| Signal | T-Code | Behaviour |
|---|---|---|
| Alpha | L0 | Always transmitted |
| Beta | L1 | Always transmitted |
| Volume | V0 | Causal attack/release damping |
| Carrier frequency | C0 | Optional, slew limited |
| Pulse frequency | P0 | Optional, slew limited |
| Pulse width | P1 | Optional, slew limited |
| Rise time | P3 | Optional, slew limited |
| Pulse interval random | P2 | Not transmitted |

## Default ranges

- Volume: 40–100
- Carrier frequency: 50–100
- Pulse frequency: 50–99
- Pulse width: 5–65
- Rise time: 0–80

Ranges are percentages of the corresponding ReStim axis limits. ReStim remains responsible for physical axis limits.

## Signal behaviour

Alpha/Beta reproduce a circular A/B/C path from a single causal position stream. Additional axes were calibrated against Restim Funscript Processor reference output and then validated through live testing.

Frequency axes are slew-limited to 20 percentage points per second. Pulse width and rise time are limited to 10 percentage points per second. Volume uses 650 ms attack, 1200 ms release and a 1.5 low-level response curve.

## Input inversion

The optional input inversion applies `L0' = 1 − L0` before speed estimation and synthesis. Changing orientation resets causal speed history to avoid a false movement spike.
