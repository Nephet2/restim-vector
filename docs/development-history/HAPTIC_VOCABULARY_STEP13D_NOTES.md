# Haptic Vocabulary Lab Step 13D

Calibration and display-maintenance iteration.

- Corrects the live Alpha/Beta indicator to match the ReStim A/B/C display orientation.
- Adds browser-side interpolation so the 4 Hz status feed is presented more smoothly.
- Adds a **Show live position** checkbox; disabling it hides only the display dot.
- Leaves alpha/beta generation, circular motion, hardware transmission, operator scaling and articulation curves unchanged.
- The green indicator is explicitly treated as advisory telemetry, never as part of the control path.
