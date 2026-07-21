# Project Gwendolyn — G0.1 Step 5

This increment removes ambiguity from the companion transition indicator.

## Changes

- Adds an explicit label above the progress bar.
- While moving, the label reads `Transition progress — n%`.
- When settled, the label reads `Transition complete — 100%` (or the returned completed percentage).
- Adds progressbar accessibility attributes and keeps `aria-valuenow` synchronized.
- No signal-generation, safety-boundary, API, or companion-command semantics changed.

## Test focus

Apply a 10-second ceiling transition and confirm the label counts upward with the bar, then changes to `Transition complete — 100%`.
