# Release Notes — Step 18A14.2

## Fixed

- Unified Performance Conductor panel remaining at Idle while Howl sources were active.
- Malformed JSON errors caused by POSTing to GET-only conductor-state endpoints.
- Funscript losing video synchronisation after Stop followed by Play.

## Diagnostics

- Browser API parsing now reports the endpoint, status and a short raw-response excerpt for non-JSON replies.
- Stop/resume alignment is recorded in `howl_commissioning.jsonl`.

## Validation

548 automated tests pass.
