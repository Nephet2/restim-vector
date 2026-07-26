# Haptic Pattern Foundation — Step 14A

Step 14A adds a compact pattern conductor above the established haptic scene library.

## Factory patterns

- Explore
- Narrow and Widen
- Orbit

Each pattern is an ordered list of existing scene identifiers, hold durations and transition durations. Orbit includes a reverse circular phase.

## Safety and architecture

Patterns call the same validated scene-application function used by the manual scene library. They do not create a second signal path. Operator scaling limits, articulation bounds, Hard Neutral and downstream ReStim calibration remain authoritative.

The operator can start, stop, skip to the next scene and select a bounded repeat count. Stopping a pattern leaves the current scene active rather than introducing an abrupt neutral event.
