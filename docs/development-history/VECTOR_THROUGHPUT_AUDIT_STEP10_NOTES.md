# Vector Throughput Audit Step 10

- Fixed the intermittent response-selector apply race across P0 slew, C0 slew, and P0 release damping.
- A selected value is now retained as a pending value until the server confirms it.
- Status polling cannot overwrite pending or in-flight selections.
- Apply buttons disable and show `Applying…` while requests are in flight.
- Failed requests retain the chosen value for a clean retry.
- C0 remains 100%/s recommended; P0 remains 100%/s with 0.10 s release recommended.
