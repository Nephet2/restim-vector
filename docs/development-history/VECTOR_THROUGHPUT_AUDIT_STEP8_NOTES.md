# Vector Throughput Audit — Step 8

## Changes

- P0 internal release damping now defaults to 0.10 seconds and is labelled recommended.
- P0 final ReStim-facing slew remains capped at 100 percentage points per second.
- Added a collapsible C0 response test panel with selectable 20, 50, and 100 %/s rates.
- Added passive C0 throughput diagnostics: start, requested target, transmitted value, first-change time, time-to-target, and effective rate.
- C0 behaviour remains unchanged at the 20 %/s default until an operator applies a test rate.

## Test intent

Use the same controlled range-step method previously used for P0. Compare 20, 50, and 100 %/s while observing both measured timing and subjective signal response. No Immediate option is exposed.
