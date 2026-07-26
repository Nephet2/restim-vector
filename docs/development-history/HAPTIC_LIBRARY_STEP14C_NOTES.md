# Step 14C — Library Repair and Rate-Matched Source Handover

## Haptic Library repair

- Replaced grouped optgroup rendering with ordinary native options prefixed `Scene —` and `Pattern —`.
- This avoids the clipped dropdown behaviour observed in the Windows browser shell.
- Scene and pattern engines remain separate internally.

## Source handover

- Smooth source handover now uses a short fixed bridge of approximately 0.35 seconds.
- Vector estimates MFP's full up/down cycle frequency from the current command-leg duration.
- Darling is started or retimed to that estimated frequency before either handover direction.
- Darling phase and direction are aligned to the current MFP position before MFP-to-Darling transfer.
- Volume is held through the bridge within existing operator limits.
- An unavailable MFP source is still rejected without dropping the current source.
- Hard Neutral remains absolute.

## Validation

- 285 automated tests passed.
- Python compilation passed.
- Control-panel JavaScript syntax passed.
