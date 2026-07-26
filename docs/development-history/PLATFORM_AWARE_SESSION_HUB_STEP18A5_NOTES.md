# Step 18A5 — Platform-Aware Session Hub and Howl Clock Sync

This milestone separates ReStim/Vector and Howl/Coyote as distinct execution platforms beneath Gwendolyn.

## Session Hub
- Explicit platform choice: ReStim / Vector or Howl / Coyote.
- Platform-specific launch order and readiness presentation.
- Universal safety checks plus adapter-specific checks.
- Howl sessions omit ReStim and MultiFunPlayer launch.

## Howl
- Optional following of Vector's authoritative session clock.
- Play/pause mirroring and seek correction beyond a configurable drift tolerance.
- Duration mismatch guard.
- Live Vector time, Howl time, offset and synchronisation state.
- Howl-specific Gwendolyn permissions consolidated on the Howl page.

## Gwendolyn
- Receives one explicit active execution platform.
- Howl sessions suppress Vector action proposals.
- Vector sessions suppress Howl action proposals.

## Navigation
Operational surfaces open in new tabs to preserve live page state.
