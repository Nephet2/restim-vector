# Project Darling — Step 6: Motion Presets and Smooth Handoffs

Preset dimensions:
- Motion character: Sine or Triangle
- Position: Full, Focus on base, or Focus on top
- Intensity: Gentle, Steady, or Firm

Initial tuning:
- Full: centre 0.50, amplitude cap 0.45
- Base: centre 0.25, amplitude cap 0.22
- Top: centre 0.75, amplitude cap 0.22
- Gentle: 45% of the position cap at 0.50 Hz
- Steady: 72% of the position cap at 1.00 Hz
- Firm: 100% of the position cap at 1.80 Hz

Handoff behaviour:
- Presets do not snap immediately into a new waveform.
- Darling decelerates under its existing speed and acceleration limits.
- It travels to whichever endpoint of the requested motion is closest.
- The new sine or triangle motion begins from rest at that endpoint.
- Frequency and amplitude remain subject to the existing graceful reshaping.
- Hard Neutral and Vector live/dry-run behaviour are unchanged.

History controls:
- Capture baseline
- Return to baseline
- Repeat current
- Back one step

Vector:
- No mapping or signal-generation changes.
