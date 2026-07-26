# Step 16A — Gwendolyn Live and Heart-Rate Foundation

- Adds configurable default, session-specific, or silent opening behaviour.
- Adds an explicit wait-for-start-cue option.
- Adds browser-side Bluetooth LE Heart Rate Service acquisition for standard chest straps.
- Heart rate is observational telemetry only; it has no output-control authority.
- Sends bounded BPM samples to Vector for freshness, trend, state telemetry, and event logging.
- Marks the signal stale after five seconds without a reading.
