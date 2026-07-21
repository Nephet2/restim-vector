# Vector Throughput Audit — Step 2

This diagnostic build adds an adjustable P0 slew-rate control without changing ReStim transport, C0 behaviour, operator ranges, Hard Neutral, or companion safety boundaries.

Selectable P0 rates:

- 20 percentage points/second (existing behaviour)
- 50 percentage points/second
- 100 percentage points/second
- Immediate (implemented as 1000 percentage points/second; effective response remains limited by the 25 Hz Vector/ReStim send cadence)

Use the same large P0 range step at each setting. Compare:

- first changed P0 transmission
- time to target
- measured effective rate
- subjective perceptibility

The P0 response-test panel is a collapsible section to support compact screenshots. C0 remains on the original shared frequency slew setting for this experiment.
