# Haptic Vocabulary Lab — Step 13E

Step 13E is a focused control repair and display simplification.

## Changes

- Removed the lagging live Alpha/Beta position dot and its visibility checkbox.
- Rotated the static Alpha/Beta range representation by 180 degrees following operator calibration against ReStim.
- Added a **Reverse** checkbox for continuous circular motion. It is disabled outside circular mode.
- Repaired the compact Darling generator controls in Vector:
  - Sine and Triangle selection
  - Start and Stop
  - Slower and Faster
  - genuine preview running in Dry Run while downstream remains neutral
  - live running after live output is explicitly enabled
- Clarified Darling state as **Stopped**, **Preview running**, or **Live running**.
- Preserved all working articulation curves and Session Hub behaviour.

## Safety behaviour

Dry Run now permits the deterministic generator to run for preview and diagnostics, but Vector continues to transmit neutral output. Live output still requires the existing explicit confirmation. Hard Neutral remains authoritative.
