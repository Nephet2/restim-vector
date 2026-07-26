# Native Session Transport — Step 17A8B

Step 17A8B promotes Script Hub / native funscript playback to the preferred desktop source and adds a no-video internal transport.

## Session Hub

- Script Hub is the default preferred source for new session packages.
- MultiFunPlayer launch is optional and disabled by default.
- A session can be ready with ReStim plus a valid funscript and no media file; this uses the internal transport.
- When media is selected, the configured video player remains the authoritative clock source.

## Script Hub transport

The same loaded funscript can use either:

- **Video player clock** — follows MPC-HC play, pause and seek.
- **Internal clock** — play, pause, restart, seek and rate control without video.

The internal transport remains inside the existing Vector source, geometry, texture, limits, Hard Neutral and ReStim output pipeline. It does not bypass safety or capability controls.

## Compatibility

MFP remains a selectable input and optional Session Hub launch for comparison and compatibility.
