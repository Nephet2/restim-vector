# Step 18C1 — Gwendolyn–Howl Capability Contract

Step 18C1 introduces a live, machine-readable contract between Gwendolyn and Howl.

## Endpoints

- `GET /api/howl/capabilities` returns the current Howl state and the complete command manifest.
- `POST /api/howl/capabilities/execute` executes one available, permitted command and returns structured before/after state plus confirmation.

## Contract principles

- Gwendolyn controls stable commands, never browser buttons.
- Availability is calculated from live source state.
- Per-capability permissions are included in every command record.
- Approved commands may execute automatically; Ask requires `confirmed: true`; Manual-only commands are rejected.
- Every successful command produces a structured confirmation and a commissioning-log event.

## Native command families

- Transport: play, pause, stop, seek, mute and unmute.
- Sources: onboard activity, next activity, Session Hub funscript, indexed HWL and return to score.
- Bounded power trim: channel A, channel B or both; small or proportional large step.
- Frequency: whole range, lower limit or upper limit by 10%, plus exact values.

HWL transform preview and apply are represented in the manifest but remain explicitly manual-only in this first contract. This is intentional: the contract tells Gwendolyn what is not yet delegated rather than allowing her to infer capability from the page.
