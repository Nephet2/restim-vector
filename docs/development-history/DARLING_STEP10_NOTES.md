# Darling Step 10 — Transition Governor and Interface Simplification

## Functional change

Position and waveform preset handoffs now use a dedicated transition governor rather than Darling's full waveform limits.

Default handoff envelope:

- maximum transition speed: 0.35 position units/s
- maximum transition acceleration: 1.50 position units/s²

The transition governor:

- preserves current and target tempo
- preserves current and target intensity
- preserves the requested waveform and position destination
- moves to the nearest suitable endpoint
- prevents a preset handoff from being interpreted by Vector as a sudden high-speed stroke
- leaves normal waveform speed and acceleration limits unchanged after arrival

The speed correction is the primary protection against transition-related volume spikes. No artificial volume ducking was added in this step.

## Interface changes

Vector:

- retained a single module navigation row
- removed the duplicate Gwendolyn Live launch from the status area
- shortened Darling actions to Dry run and Enable live
- removed the redundant Open Darling control from the source panel
- grouped manual texture controls as Volume range, Texture character, and History and baseline

Darling:

- simplified the page heading to Motion control
- retained Project Darling as the module identity in the subtitle
- clarified that preset changes preserve commissioned tempo and intensity
- identifies handoffs as governed

Safety state visibility, Hard Neutral, source selection, and live arming are unchanged.

## Verification

- 228 automated tests passed
- Python compilation passed
- Darling and Vector browser JavaScript syntax checks passed
