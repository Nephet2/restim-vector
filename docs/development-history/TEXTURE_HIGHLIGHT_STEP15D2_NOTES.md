# Step 15D2 — Independent Active-State Highlighting

## Purpose
Preserve the active Haptic Library highlight while applying a Texture Library character in the VR Control page.

## Behaviour
- Applying a texture updates only the texture active state.
- The active movement tile remains highlighted throughout.
- Applying a movement continues to leave the active texture tile highlighted.
- No signal generation, scene, pattern, texture, handover, or safety behaviour changed.

## Root cause
The texture click handler rendered active states and then rebuilt both tile libraries. Rebuilding replaced the movement buttons after their active class had been applied, leaving them white until the next polling refresh.
