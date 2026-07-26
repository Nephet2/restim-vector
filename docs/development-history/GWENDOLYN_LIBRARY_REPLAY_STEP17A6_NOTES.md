# Step 17A6 — Library Approval and Session Replay

This step adds a local-first approval and review layer around Gwendolyn.

## Library permissions

Every movement scene, movement pattern, texture character and texture pattern has one of three permissions:

- **Approved for Gwendolyn** — available for bounded assisted/delegated choices.
- **Manual only** — remains fully available from Vector, but Gwendolyn cannot select it.
- **Hidden from Gwendolyn** — excluded from Gwendolyn's working repertoire while remaining locally available for manual operation.

The permission editor is in the Vector operator panel. Manual operation remains the product foundation and requires no AI connection.

## Session replay

Gwendolyn Live can list and load the local JSONL sidecars created by session logging. Replay is read-only and has no physical-output path. It reconstructs the technical event sequence and reports deterministic counts for proposals, executions, failures/rejections, user reports and connections.

## Safety and privacy

- Local limits and Hard Neutral remain authoritative.
- Replay never executes an action.
- Exact spoken dialogue is not added beyond what the existing technical log records.
- No cloud upload is introduced.
