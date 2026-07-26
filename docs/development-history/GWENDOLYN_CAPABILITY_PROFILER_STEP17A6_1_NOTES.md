# Step 17A6.1 — Capability Permissions and Profiler Foundation

- Adds explicit Approved / Ask first / Manual only permissions for rhythmic modes, scene and pattern changes, texture changes, same-intensity variation, autonomous check-ins, and ending/ramp-down control.
- Keeps capability authority separate from per-item library permissions.
- Adds a local-only advisory Funscript Profiler at `/profiler`.
- The profiler reports duration, density, range, speed, broad build/recovery cycles, late trajectory, likely genre, likely ending shape, and rhythmic-transform suitability.
- Heuristic labels are advisory and never alter playback or physical output.
