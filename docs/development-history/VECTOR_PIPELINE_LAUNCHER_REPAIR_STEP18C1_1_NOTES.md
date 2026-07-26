# Step 18C1.1 — Vector Output Pipeline and Launcher Regression Repair

This hotfix repairs a regression introduced when the visible Operating Mode control was removed.

## Repairs

- Removed stale browser JavaScript references to the deleted Operating Mode select. Those references stopped the Vector page script before live status refresh and control bindings completed.
- Removed the hidden legacy Operating Mode select entirely.
- Restored continuous native Script Hub alpha/beta/volume generation regardless of a previously selected Howl session platform. Session platform continues to constrain delegated Gwendolyn capabilities, but no longer silently suppresses manual Vector signal generation.
- An explicit **Launch ReStim** action now establishes and persists the ReStim / Vector platform so an older Howl selection cannot leave launch state and capability scope out of step.
- ReStim startup messaging is source-aware rather than always saying it is waiting for MFP.
- Added a visible Vector pipeline readout distinguishing disconnected, connected/waiting, neutral and transmitting states.

## Expected commissioning result

With Script Hub selected and its clock locked, the Vector page should report:

`Output pipeline: Script Hub → Vector → ReStim · transmitting`

Alpha, beta and volume should update and ReStim should receive output without any Operating Mode selection.
