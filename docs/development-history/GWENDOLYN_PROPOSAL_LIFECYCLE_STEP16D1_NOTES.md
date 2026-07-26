# Step 16D1 — Proposal Lifecycle and VR Approval Controls

This milestone makes bounded proposals terminal and visible across the live-performance surfaces.

- Failed executions clear immediately and no longer block the next request.
- Gwendolyn receives an explicit failed tool result and is instructed not to describe the action as still processing.
- Successful, failed, and rejected proposals are removed from the shared pending state.
- VR Control displays a pending proposal only while genuine operator attention is required.
- VR Control can approve or reject the proposal in the owning Gwendolyn Live tab.
- Cross-tab commands use `BroadcastChannel`, with a local-storage fallback.
- A single-execution guard prevents duplicate cross-tab commands.

The signal engine, action vocabulary, hardware limits, and Hard Neutral path are unchanged.
