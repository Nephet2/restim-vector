# Project Gwendolyn — Isolated Step 6

A bounded session-history layer now stores complete operator range snapshots
before every successful texture, volume, volume-range or baseline action.

New actions:

- A little more: repeat the current repeatable action.
- Back one step: restore the immediately preceding snapshot exactly.
- Previous setting: conversational alias for Back one step.
- A little less: conversational alias for Back one step.

History stores all five operator ranges, not just a scene name. Repeated Back
commands therefore walk through the actual prior states.

Return to baseline remains separate and restores the captured session baseline.
The history depth is bounded to twenty snapshots.
