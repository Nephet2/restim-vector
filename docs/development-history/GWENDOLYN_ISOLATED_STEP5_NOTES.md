# Project Gwendolyn — Isolated Step 5

Four bounded volume actions are added to the manual operator panel, strict
command matcher and AI action vocabulary.

- Increase volume shifts the complete Volume window upward. At 100% ceiling,
  further presses raise the floor.
- Decrease volume shifts the complete window downward. At 0% floor, further
  presses lower the ceiling.
- Increase volume range widens the window.
- Decrease volume range narrows the window.

Each press changes bounds by five percentage points. Repeating the same action
deepens it. Switching to a different action starts from the captured session
baseline.

All actions still use the operator's 0–100 bounds and the deterministic Vector
execution layer.
