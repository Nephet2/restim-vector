# Step 18B1 — Windows Interface Consolidation and Safe Defaults

## Scope

This first consolidation pass establishes Gwendolyn's own visual identity on the Howl workspace and removes unnecessary permission ceremony.

## Changes

- Introduced a Gwendolyn design system with quieter surfaces, improved spacing, rounded panels, restrained violet accent, clearer typography and responsive layouts.
- Reframed the Howl page as a performance workspace rather than a ReStim adapter test page.
- Replaced the technical UPC presentation with a compact **Now playing** card.
- Condensed Howl permissions into a single visible **Approved** access state with individual controls under progressive disclosure.
- Corrected the Howl permission save request to use the API's `key` field. The prior page sent `capability`, so apparently saved changes were rejected and not persisted.
- Changed the browser fallback for missing Howl permission records from Ask to Approved, matching application defaults.
- Preserved all existing controls and platform safety/firewall behaviour.

## Design direction

Quiet control room rather than engineering test bench: sophistication remains available, but ordinary operation is presented first and diagnostics remain secondary.
