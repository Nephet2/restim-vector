# Vector Throughput Audit — Step 7

Adds a controlled P0 internal release-damping experiment.

Selectable P0 release values:

- 1.50 s — prior/current behaviour
- 0.75 s
- 0.30 s
- 0.10 s — sharpest test setting

The release setting changes the internal P0 activity envelope while preserving its current level, avoiding a discontinuity when the setting is applied.

The proven-stable ReStim-facing P0 slew guard remains fixed/configurable up to 100 percentage points per second. No unrestricted Immediate mode is restored.

The waveform capture now reports the percentage of frames on which the final P0 slew guard materially changed the generated value (tracking error >= 0.05 percentage points). This helps identify whether reducing internal damping merely moves the bottleneck downstream.
