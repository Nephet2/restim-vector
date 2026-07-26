# Step 18A10 — Howl Transformation Library

Adds a non-destructive interpretation layer between an indexed HWL source and Howl.

## Initial transforms
Baseline, Lighter, Smoother, More pronounced, Channel A focus, Channel B focus, Wider separation, Narrower separation and Swap channels. Rhythmic phrasing supports half, original and double phrasing while preserving source duration.

## Safety boundary
The source file is never modified. Amplitude is clamped to 0–1 and a peak limiter prevents transformed amplitude exceeding the source peak. Every transformed result loads paused; mute, power and frequency limits remain unchanged.
