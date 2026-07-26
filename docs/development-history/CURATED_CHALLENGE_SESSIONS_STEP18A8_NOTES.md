# Step 18A8 — Curated Challenge Sessions

## Purpose

Turn the analysed local HWL library into a transparent, bounded session-selection layer without allowing curation to bypass user review or hardware limits.

## Implemented

- filters candidates to files that are present, analysed and not excluded;
- accepts minimum and maximum duration, challenge, novelty and favourite-bias preferences;
- derives a factual challenge estimate from variability, high-amplitude proportion, transition density and mean amplitude;
- scores candidates against the requested challenge and novelty targets;
- explains why each candidate was selected;
- provides map preview before loading;
- loads a chosen curated file paused and never starts playback automatically;
- records local selection counts and a bounded local curation history so novelty can favour less-used files;
- preserves Howl as device authority and leaves mute, power and frequency limits unchanged.

## Deliberate boundary

Step 18A8 does not autonomously press Play, raise power, or conceal the selected file. A curated choice is a recommendation and paused load, not an unreviewed physical action.

## Next

- commission selection quality across the 29-file test library;
- refine the challenge estimator from real session feedback;
- connect curated-session intent and selected-file rationale to Gwendolyn Live;
- proceed to Step 18A9 persona profiles in parallel with voice commissioning.
