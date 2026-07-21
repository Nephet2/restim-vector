# Vector Throughput Audit — Step 1

This increment adds passive Pulse Frequency (P0) throughput instrumentation. It does not change the signal-generation, slew-limiting, send-rate, or safety behaviour.

## What is measured

Whenever the operator changes or trims the P0 range, Vector records:

- P0 value being transmitted when the range command was accepted
- first generated P0 target after the range change
- latest P0 value successfully sent to ReStim
- time from range command to first changed P0 send
- time from range command to reaching within 0.5 percentage points of the first generated target
- effective percentage-points-per-second rate
- configured Vector frequency slew rate

## Where to see it

Expand **Diagnostics** in the browser panel. Four new cards appear:

- P0 throughput state
- P0 start / requested / sent
- P0 first change / target
- P0 effective rate

## First test

1. Connect MFP, Vector, and ReStim normally.
2. Enable Live P0.
3. Play Howl Sync Test at a reasonably steady section.
4. Expand Diagnostics.
5. Shift the Pulse Frequency range using a + or - range trim button.
6. Observe the values until the target is reached.
7. Repeat in the opposite direction.

This measurement proves Vector's own response and successful send timing. It does not yet prove when ReStim applies the received P0 value internally.

## Test status

60 automated tests pass.
