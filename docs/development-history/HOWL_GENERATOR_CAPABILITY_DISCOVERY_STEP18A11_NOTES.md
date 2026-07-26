# Step 18A11 — Howl Generator Capability Discovery

## Purpose
Commission Howl internal activities as a possible continuous, Vector-like live source.

## Added
- Restored and promoted activity selection in the Howl interface.
- Conservative **Load paused** remains available.
- Added **Switch live**, sending `load_activity` with `play: true`.
- Captures request latency and before/after player title, playing state and position.
- Leaves mute, power and frequency limits unchanged.

## Commissioning questions
1. Is there an audible or physical gap when switching activity to activity?
2. Is switching from an HWL/funscript score to an activity equally continuous?
3. Does the new activity begin from a neutral or discontinuous state?
4. Does Howl preserve power, mute and frequency limits?
5. Is the transition suitable for delegated Gwendolyn/Darling control?

The HTTP request time is diagnostic only; physical continuity must be judged in a conservative live test.
