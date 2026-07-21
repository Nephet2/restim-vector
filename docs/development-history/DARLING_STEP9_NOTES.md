# Darling Step 9 — Expressive Motion Continuity

Step 9 makes motion changes preserve the commissioned feel and expands Darling's expressive range.

## Changes

- Waveform changes between Sine and Triangle preserve live tempo and intensity current/target values.
- Position changes preserve live tempo and intensity current/target values.
- Added `More focus on base` and `More focus on top` position landmarks.
- Added perceptual tempo controls:
  - Slower / Faster use proportional changes with a useful minimum step.
  - Much slower / Much faster use larger proportional changes and shorter ramps.
  - All requests remain bounded by current speed and acceleration limits.
- Added tempo perception readout:
  - Motion below 2.5 Hz
  - Crossover from 2.5 to 3.5 Hz
  - Intensity above 3.5 Hz
- Existing precise additive API remains available for compatibility and testing.
- Vector mapping and safety authority remain unchanged.

## Validation

- 225 automated tests passed.
- Python compilation passed.
- Darling browser JavaScript syntax check passed.
