# Haptic Vocabulary Lab Step 13K — Scene Selector Repair

Separates the scene selected in the dropdown from the scene currently active in Vector.

- Live polling no longer forces the selector back to the active scene.
- Selecting a factory or custom scene remains latched until the user changes it.
- A scene becomes active only after Apply succeeds.
- The scene summary and delete-button state update locally when selection changes.
- Existing motion generation, articulation, operator limits, safety controls, and scene save/delete behaviour are unchanged.
