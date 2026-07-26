# Release Notes — Step 18A7C

Step 18A7C turns the local HWL library and Script Map into a live Howl playback path.

The selected file is transferred to Howl using its official Base64 `load_hwl` API and is always loaded paused. Once the user separately starts playback, Howl's own player clock moves the open HWL map and supplies current/upcoming passage context to Gwendolyn.

This is the first end-to-end path from a user-owned HWL file, through local factual analysis, into Howl playback and live conductor awareness.
