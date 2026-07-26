# Haptic Vocabulary Lab Step 13G

This maintenance iteration consolidates Darling as an internal Vector source and calibrates selected Alpha/Beta sub-ranges against ReStim.

## Changes

- Removed the visible Darling navigation entry from Session Hub and the legacy Darling page navigation.
- Kept the compact Darling generator inside Vector as the supported operator surface.
- Made MFP → Darling switching deterministic: selecting Darling stops any stale internal-generator state, releases source ownership, selects Darling, and enters dry-run mode.
- Calibrated the UI path anchors to the established ReStim alpha/beta path:
  - A = UI 0° / physical 0°
  - B = UI 120° / physical 135°
  - C = UI 240° / physical 225°
- Selected A-B, B-C and A-C ranges now traverse the corresponding ReStim regions.
- Continuous circular motion and its Reverse checkbox are unchanged.
- Operator scaling and articulation curves are unchanged.

The `/darling` route remains internally available for compatibility and diagnostics, but it is no longer presented as a separate product surface.
