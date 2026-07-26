# Step 18A14.2 — Live UPC and Verified Stop Resume

This hotfix repairs two independent commissioning defects.

- The Unified Performance Conductor browser panel now reads its GET state endpoints with GET requests rather than posting to them. Non-JSON responses are surfaced with the endpoint, HTTP status and a bounded raw-response excerpt instead of silently leaving the panel at Idle.
- Play after a conventional Howl Stop/reset now treats an active funscript as a fresh clock join. Before playback starts, Howl seeks to the fresh authoritative session-clock position and confirms the applied position.
- Pause/resume remains unchanged because Howl already preserves position on pause.
- The alignment event is appended to the commissioning log as `stop_resume` with requested, applied and confirmed positions.

FOCStim pattern visibility observed during ReStim startup is recorded as a discovery lead only. This build does not claim a controllable FOCStim catalogue until a supported local interface is identified.
