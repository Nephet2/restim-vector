# Step 17A8C — Core Mapping Laboratory

This milestone separates source timing from alpha/beta geometry so physical smoothness can be commissioned directly.

## Mapping modes

- **Smooth velocity path (default):** derives signed path velocity from T0, applies a low-pass filter and an explicit acceleration limit, integrates phase continuously, and keeps path radius fixed. Source acceleration is not used to reshape geometry.
- **Position path:** maps T0 position directly to the selected circular or directed path at a fixed radius.
- **Legacy speed-radius:** preserves the previous Edger-derived behaviour for side-by-side comparison.

## Commissioning controls

The Alpha/Beta motion panel now exposes mapping mode, radius, speed smoothing, and acceleration limit. The same mapping works for continuous circular motion and directed ABCBA-style arcs.

## Safety and continuity

All modes remain inside Vector's existing operator limits, Hard Neutral, source handover, texture processing and ReStim output path. Switching mapping resets the mapping integrator to avoid carrying stale phase velocity into the new model.
