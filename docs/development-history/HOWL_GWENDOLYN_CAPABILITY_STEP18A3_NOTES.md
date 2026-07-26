# Howl Adapter Step 18A3 — Gwendolyn Capability Adapter

Step 18A3 places the commissioned Howl manual adapter behind Gwendolyn's existing proposal, permission, approval and execution boundary.

## Included

- A dedicated `propose_howl_action` realtime tool.
- Bounded Howl actions for mute/unmute, play/pause, hold, channel A/B/both power trims of 1 or 5 units, frequency-range shifts of 0.01–0.05, and loading an exact installed activity in the paused state.
- Live Howl status and installed activity identifiers are added to Gwendolyn's session brief when the phone is reachable.
- Five visible capability permissions: playback, mute, power, frequency and activity selection.
- Power, frequency and activity capabilities default to **Ask first**. Playback and mute default to **Approved**.
- Every Howl proposal waits for explicit operator approval in this commissioning milestone, even when general auto-execute is enabled.
- Execution reports the state returned by Howl; Howl remains the downstream device and limit authority.

## Excluded

- Arbitrary seek commands.
- Power changes larger than five Howl units.
- Unbounded frequency changes.
- Starting an activity automatically when it is loaded.
- Direct Coyote BLE control from Vector.
- Logging or exposing the Howl bearer key.
