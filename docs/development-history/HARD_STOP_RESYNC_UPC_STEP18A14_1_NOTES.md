# Step 18A14.1 — Hard Stop Resume Re-synchronisation and UPC State Reporting

## Purpose

Repair two separately observed defects in the Step 18A14 commissioning build.

1. The Unified Performance Conductor panel remained at Idle/None even while a source was loaded.
2. Resuming from Hard Neutral could release output before an active funscript had rejoined the authoritative media clock.

## Behaviour

- The UPC panel now refreshes its active source snapshot once per second and immediately after a Vector funscript is loaded.
- Source identity, transport, position, clock, return target and interpretation remain visible through Hard Neutral.
- Resume with an active funscript keeps Hard Neutral latched while Howl is stopped, sought to the fresh authoritative session position and confirmed.
- Playback is restored only when the authoritative clock says the media is playing.
- If no fresh clock exists or the seek cannot be confirmed within 0.75 seconds, Resume is blocked and Hard Neutral remains latched.
- Ordinary Howl pause/resume behaviour is unchanged.
- Resume alignment is appended to the local commissioning log as a `resynchronisation` event.

## Commissioning checks

1. Load a funscript while MPC-HC is playing and confirm the UPC panel identifies it within one second.
2. Press Hard Neutral while the video continues.
3. Press Resume and confirm Howl joins the current video position before output resumes.
4. Repeat with MPC-HC paused; Howl should seek and remain paused.
5. Disconnect or stale the authoritative clock; Resume should remain safely blocked.

## Automated validation

546 tests pass, including new tests for successful re-synchronisation, safe blocking without an authoritative clock, and live UPC refresh wiring.
