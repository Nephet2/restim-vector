# Step 18A12 — Howl Live Conductor

## Purpose
Promote Howl's commissioned seamless activity switching into a supported live-conduction mode.

## Behaviour
- Explicit Score and Generator source modes.
- Live activity switching, Next activity, Hold through existing Howl hold, and Return to score.
- Entering generator mode remembers the current analysed HWL record, position and playing state.
- Returning reloads the original HWL, seeks to the remembered position and resumes when it was previously playing.
- Generator mode suspends HWL passage narration and publishes a truthful live-generator context.
- Mute, power and frequency limits are not changed by source transitions.
- Recent transitions are retained in a bounded in-memory diagnostic log.

## Commissioning basis
Human testing of Step 18A11 found no perceptible dropout for activity-to-activity or HWL-to-activity switching.
