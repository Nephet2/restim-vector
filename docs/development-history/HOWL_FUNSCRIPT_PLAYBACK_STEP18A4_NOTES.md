# Howl Adapter Step 18A4 — Funscript Playback and Proportional Power Control

Vector can send the funscript currently selected in Session Hub directly to Howl. The file is validated locally, transferred as complete funscript JSON, and loaded paused. Loading never changes Howl power and never starts playback automatically.

## Power model

Small power trim remains one Howl unit. Large power trim is calculated independently for each channel from Howl's latest reported limit:

`large_step = max(1, round(min(5, channel_limit * 0.05)))`

For a both-channel command, Channel A and Channel B receive their own calculated increments. Howl continues to clamp all results to its configured limits.

## Gwendolyn

A new ask-first capability allows Gwendolyn to propose loading the current Vector funscript into Howl paused. Start, pause, mute, bounded power, frequency and activity controls remain under the existing permission framework.
