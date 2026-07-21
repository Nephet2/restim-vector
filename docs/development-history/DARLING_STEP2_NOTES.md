# Project Darling — Step 2: Sine Wave and Robust Inputs

Darling remains offline-only at:

`http://127.0.0.1:8765/darling`

Implemented:
- transactional input validation: invalid requests do not mutate the last valid configuration;
- visible client-side and server-side rejection messages;
- immediate recovery after correcting an invalid value;
- mouse-wheel input on every numeric field;
- Shift + wheel changes values by ten field steps;
- true sine-wave block with centre, amplitude, frequency, and phase;
- exact peak speed and acceleration calculations;
- explicit feasibility warning;
- impossible sine requests are rejected, never silently slowed or reshaped;
- provisional engineering limits of 20 units/s and 600 units/s²;
- 50 ms UI refresh and expanded trace history.

For a sine:
- peak speed = amplitude × 2πf
- peak acceleration = amplitude × (2πf)²

A full-range 5 Hz wave with centre 0.5 and amplitude 0.5 requires about:
- 15.71 units/s peak speed
- 493.48 units/s² peak acceleration
