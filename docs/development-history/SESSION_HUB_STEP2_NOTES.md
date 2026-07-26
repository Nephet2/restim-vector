# Session Hub Step 2 — Launch Dashboard

This iteration builds on Session Hub Step 1 without changing the validated signal-generation algorithms.

## Added

- Launch Session button starts ReStim, MultiFunPlayer, and MPC-HC in sequence.
- MPC-HC receives the selected media path when launched.
- Individual launch buttons for ReStim, MultiFunPlayer, MPC-HC + media, and an optional second Vector instance.
- Local process status for applications launched by Session Hub.
- Vector is not relaunched by the main Launch Session action because it is already hosting Session Hub.
- All operator scaling axis checkboxes now default to enabled on a fresh configuration:
  - Volume
  - Carrier Frequency
  - Pulse Frequency
  - Pulse Width
  - Rise Time

Existing persisted settings remain authoritative after they are loaded.

## Deliberately unchanged

- No automatic MFP, Buttplug, ReStim, or hardware connection.
- No automatic playback start.
- No hardware-output changes.
- No circle generator or attenuation response curves yet; those remain the next focused haptic-vocabulary milestone.

## Validation

- 246 automated tests pass.
- Python compilation passes.
- Session Hub browser JavaScript syntax passes Node.js validation.
