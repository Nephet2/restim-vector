# Step 16E1 — Terminal Action Isolation and Validation Cleanup

This maintenance step closes the remaining stale-proposal path observed at the end of a successful live session.

## Behaviour

- Stop and hold actions are isolated when the realtime model accidentally bundles them with another bounded action.
- Conversational closing language remains conversational; it is not represented as a second physical action.
- Failed validation or execution is retained in the Live event log but removed from the active proposal panel.
- A failed proposal no longer leaves disabled Approve/Reject controls around a dead item.
- Start, history and baseline actions remain strict single-action requests.

No signal-generation, movement, texture, range, source or safety authority changed.
