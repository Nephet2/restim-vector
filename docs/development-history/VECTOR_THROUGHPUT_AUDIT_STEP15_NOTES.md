# Vector Throughput Audit Step 15

## High-priority range scaling fix

Corrects C0, P0, P1 and P3 operator range semantics.

Previously, generated calibrated values were clipped to the operator min/max range. Narrowing or shifting a range could therefore pin the live output to the upper or lower boundary and destroy variability.

Step 15 treats operator min/max as a true scaling window:

```text
normalised activity -> min + activity * (max - min)
```

When min equals max, the output is deliberately fixed at that value.

Final 0..100 bounds and per-axis slew guards remain authoritative.

P3 now defaults to the subjectively preferred and ReStim-stable 100%/s response.

Automated tests: 81 passed.
