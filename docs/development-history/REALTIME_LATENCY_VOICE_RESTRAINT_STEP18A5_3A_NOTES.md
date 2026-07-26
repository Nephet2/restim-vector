# Step 18A5.3a — Realtime Latency and Voice Restraint Hotfix

## Trigger

The first Step 18A5.3 ReStim commissioning session showed perceived voice lag, repeated service-style reassurance after ordinary speech, and a startup active-response collision.

## Changes

- Semantic VAD eagerness changed from medium to high.
- The log immediately shows `User speech stopped · transcribing`.
- Accepted transcripts are queued when a response is active and released after `response.done`.
- Timeline cues are held for the first ten seconds and whenever a response is active.
- Replies to thanks and conversational pauses are restricted to two or three words or silence.
- Availability phrases and control menus are explicitly prohibited unless support was requested.

## Validation

- 489 automated tests passed.
- Python compilation passed.
