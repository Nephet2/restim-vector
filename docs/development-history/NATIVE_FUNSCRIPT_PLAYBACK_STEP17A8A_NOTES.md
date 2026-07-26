# Step 17A8A — Native Funscript Playback

Adds a selectable **Native funscript** input beside MFP and Darling. Vector loads the funscript chosen in Session Hub, polls the authoritative MPC-HC clock, linearly interpolates the local script position, and feeds that one-dimensional source through the existing Vector geometry, texture, bounds and ReStim output pipeline.

## Commissioning boundary

- MFP remains available as the proven comparison source.
- Native playback freezes when the media clock is paused, stale or unavailable.
- Selecting Native requires a valid Session Hub funscript.
- Source handover uses the existing smooth transition governor.
- Hard Neutral and downstream hardware controls remain authoritative.

This is the desktop reference foundation for later platform-neutral and Android playback. A clockless/AI-authored funscript transport for Darling is intentionally deferred until native timestamp playback is commissioned.
