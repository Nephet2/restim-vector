# Gwendolyn G0.2 Step 2

Deterministic text refinement:

- `a little` / `slightly`: 5-point change over 5 seconds
- unqualified gentler/stronger: 10-point change over 5 seconds
- `much`: 20-point change over 10 seconds
- exact relative commands such as `increase by 5%` and `decrease by 7 points`
- exact targets such as `build to 70% over 20 seconds` remain supported
- examples are shown beneath the input instead of as deceptive placeholder text

All actions remain preview-first and pass through the bounded Companion Control API.
