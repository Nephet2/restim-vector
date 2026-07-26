# Haptic Vocabulary Lab Step 13H — Handedness Calibration

This is a narrow calibration release based on Step 13G.

## Changes

- Corrected Vector's alpha/beta handedness so ReStim's B and C sectors align while ReStim **Mirror** remains unticked.
- The correction mirrors the generated beta component about neutral; A remains fixed while B and C exchange sides.
- Compensated continuous-circle phase direction so the existing **Circular motion** and **Reverse** meanings remain unchanged for the operator.
- No changes to Darling timing, Session Hub, operator scaling, articulation curves, limits, Hard Neutral, or output enablement.

## Test

With ReStim Mirror unticked, verify:

1. Vector A–B produces ReStim A–B.
2. Vector B–C produces ReStim B–C.
3. Vector A–C produces ReStim A–B–C.
4. Circular motion retains its normal direction, and Reverse changes it.
