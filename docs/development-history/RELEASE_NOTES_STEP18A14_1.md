# Release Notes — Step 18A14.1

This hotfix makes the Unified Performance Conductor display live source state and safely re-aligns an active funscript before releasing Hard Neutral.

### Fixed
- UPC panel no longer remains at Idle after source loading.
- Active performance state refreshes every second and immediately after funscript load.
- Hard Neutral resume now re-seeks an active funscript to the authoritative session clock while output remains neutral.
- Resume is safely blocked when alignment cannot be confirmed.

### Validation
- 546 automated tests passed.
