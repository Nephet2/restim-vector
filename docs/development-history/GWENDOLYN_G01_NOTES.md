# Project Gwendolyn G0.1 — First Implementation Step

This development copy adds the first bounded Companion Control API surface.

## Added endpoints

- `GET /api/companion/state`
- `POST /api/companion/volume-target`
- `POST /api/companion/hard-neutral`

## Volume semantics

The existing operator `volume_min_pct` and `volume_max_pct` remain authoritative.
Gwendolyn controls a separate companion Volume ceiling beneath the operator maximum.
The live MFP-derived Volume dynamics continue between the operator minimum and the
current effective ceiling.

Example request:

```json
{
  "target_percent": 60,
  "transition_seconds": 10
}
```

Targets outside the current operator Volume range are rejected. Transition times
must be between 0 and 300 seconds. Requests are rejected while Hard Neutral is
latched. There is deliberately no companion Resume endpoint.

## Logging

Accepted companion actions use log type `COMPANION`, separate from ordinary
`SETTING` and signal log entries.

## Verification

Run:

```text
python -m pytest -q
```

Result at creation: `33 passed`.

## Next step

Add a plain manual test page or command-line client, then exercise the API against
ReStim Vector before introducing natural-language or voice control.
