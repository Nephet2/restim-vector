# Step 15C — Intensity and Novelty Model

This milestone adds descriptive performance metadata without changing signal generation.

- Primary intensity levers: volume, stroke rate, anatomical focus, path velocity.
- Primary novelty levers: movement, texture, articulation, sequencing.
- Factory haptic and texture items receive initial 1–3 intensity and novelty metadata.
- The VR tiles are ordered by initial perceived intensity and show compact Gentle/Moderate/Strong and Familiar/Varied/Distinctive labels.
- Rankings are deliberately defaults for later user calibration, not universal physiological claims.
- A read-only `/api/performance-model` endpoint exposes the same vocabulary for future Gwendolyn orchestration.
