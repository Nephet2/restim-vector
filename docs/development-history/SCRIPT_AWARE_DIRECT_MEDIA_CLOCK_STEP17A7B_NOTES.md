# Step 17A7B — Direct Media Clock

- Adds a local MPC-HC adapter polling the configured web endpoint, default `http://127.0.0.1:13579`.
- Reads media path, position, duration, play/pause state and playback rate from MPC-HC `variables.html`, with `status.html` fallback.
- Script Map polls through Vector at 4 Hz, avoiding browser cross-origin restrictions.
- Authoritative clock position drives the live playhead; manual play/pause/seek remain fallback controls.
- When polling becomes stale or unavailable, timeline-specific status is visibly disabled and the page returns to manual operation.
- This build does not yet send timeline context to Gwendolyn and cannot alter physical output.
- Adapter interface is intentionally isolated so HereSphere, VLC and MPV can be added later without changing the Script Map model.
