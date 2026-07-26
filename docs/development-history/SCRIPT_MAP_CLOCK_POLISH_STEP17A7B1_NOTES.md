# Step 17A7B.1 — Clocked Script Map Polish

- Script Map links from Vector open in a separate browser tab.
- The Script Map automatically loads and analyses the funscript currently selected in Session Hub.
- The configured MPC-HC endpoint is remembered locally and direct clock polling starts automatically.
- Clock controls use a non-overlapping responsive layout.
- Full-session and detailed charts use light-grey containers and render immediately via animation-frame and resize observation.
- The overview includes a clock-driven progress fill and NOW marker.
- The detailed score scrolls right-to-left beneath a fixed NOW line, retaining more future context for upcoming-passage guidance.
- Script/media filename mismatch produces a visible advisory warning.
- Manual file selection and manual playhead remain available as fallbacks.
- Timeline awareness remains advisory and cannot alter physical output in this step.
