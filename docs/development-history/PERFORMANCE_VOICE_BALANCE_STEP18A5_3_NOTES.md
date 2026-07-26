# Step 18A5.3 — Performance Voice Balance

Date: 25 July 2026

## Purpose

Refine Gwendolyn Live after commissioning on both ReStim / Vector and Howl / Coyote. The build reduces generic service-style reassurance, increases score-grounded performance language, and prevents obviously unreliable microphone transcripts from reaching the response/action layer.

## Implemented

- Added three explicit performance voice modes:
  - anticipation before meaningful passages;
  - earned positive reinforcement after demanding passages;
  - quiet companionship between useful comments.
- Suppressed repeated availability phrases unless the user expresses uncertainty, discomfort, or directly asks for support.
- Directed Gwendolyn to allow silence after a successful observation or affirmation.
- Strengthened anticipatory cue instructions so comments are grounded in the mapped passage and do not end with another offer.
- Changed Realtime turn handling so voice activity does not automatically create a response before transcription has completed.
- Added a local transcript-quality gate:
  - empty transcripts are ignored;
  - punctuation-only and unusably short transcripts are ignored;
  - unexpected non-Latin recognition artefacts are ignored;
  - concise safety and control words remain accepted.
- Added explicit handling for transcription failure with no action submitted.
- Added a live microphone status and input-level meter to Gwendolyn Live.
- Added dedicated regression tests for voice policy, transcript gating, and microphone status.

## Safety and authority

- Transcript rejection cannot change physical output.
- Accepted speech still passes through the existing platform capability firewall and bounded proposal system.
- Stop, hold, neutral, mute and other concise safety/control words remain accepted even when only one word is recognised.
- Timeline awareness remains advisory and cannot itself authorise physical escalation.

## Commissioning focus

Test on both platforms and observe:

1. Whether score-aware comments feel less repetitive.
2. Whether silence follows good comments naturally.
3. Whether soft speech is visible on the microphone meter.
4. Whether accidental or foreign-language recognition artefacts are ignored.
5. Whether short commands such as “stop”, “hold”, “softer” and “mute” remain reliable.
6. Whether Howl generic-volume requests still resolve to bounded Howl power changes.
