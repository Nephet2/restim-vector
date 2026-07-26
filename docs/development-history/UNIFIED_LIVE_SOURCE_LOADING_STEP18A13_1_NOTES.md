# Step 18A13.1 — Unified Live Source Loading and Log Repair

## Purpose

Replace source-specific loading language with one consistent rule:

> Load preserves Howl's current transport state.

A source loaded while Howl is playing continues playing. A source loaded while paused or stopped remains paused/stopped. Mute, power and frequency limits are never changed by Load.

## Unified sources

The rule applies to:

- indexed HWL files;
- curated HWL selections;
- transformed HWL interpretations;
- Howl internal activities;
- the current Session Hub / Vector funscript.

The former **Load paused**, **Switch live**, and **Send current funscript · load paused** wording is consolidated to **Load**.

## Transition record

Every source change records its source type and preserved transport state in the Howl transition history. Score-to-generator transitions retain the score position for Return to score.

## Commissioning log repair

- The exact `howl_commissioning.jsonl` path is displayed in the interface.
- **Open log folder** opens the containing Windows folder.
- A test is reported as saved only after the JSONL record has been written, flushed and synchronised to disk.
- Write failures return an explicit error and do not update the in-memory commissioning list.

## Validation

- 533 automated tests passed.
- Python compilation passed.
- Browser JavaScript regression coverage passed through the test suite.
