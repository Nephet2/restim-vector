# Step 18A13.2 — Source-Aware Return and Verified Logging

## Purpose

Make **Return to score** restore the most recently active non-generator source rather than assuming every score is an indexed HWL file, and make transition logging observable without requiring a separate manual rating first.

## Source-aware return

The active score is now represented by a typed descriptor:

- `hwl` — indexed HWL record and loop state;
- `transformed_hwl` — source record plus transformation recipe;
- `funscript` — source path and loop state.

Before entering Generator mode, Gwendolyn captures the score descriptor together with Howl's current position and transport state. Return to score reconstructs the correct source, seeks to the remembered position, and resumes only when it had previously been playing.

The Howl page displays the exact return target, source type and remembered position.

## Verified logging

Every source transition is now appended automatically to:

`%APPDATA%\\ReStimVector\\howl_commissioning.jsonl`

This means the file is created by actual source switching even before the user adds a perceptual result. A manual result such as `no_gap`, `gap`, or `spike` is appended as a separate commissioning observation linked to the most recent transition.

Writes are flushed and synchronised to disk. The interface continues to show the absolute runtime path and provides Open log folder.

## Commissioning evidence carried forward

- Internal activity to internal activity: no perceptible gap.
- HWL score to internal activity: no perceptible gap.
- Generator back to HWL: resumed at the remembered position.
- Large HWL files may require several seconds of preparation, while the eventual handover remains perceptually continuous.
