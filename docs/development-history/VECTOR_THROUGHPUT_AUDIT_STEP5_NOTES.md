# Vector Throughput Audit — Step 5

Adds passive P0 waveform-fidelity capture.

The capture records, at each 25 Hz engine frame:

- elapsed time;
- raw generated P0 target before the slew limiter;
- transmitted P0 after the slew limiter;
- tracking error.

The browser shows sample count, raw/transmitted span, maximum tracking error, and RMSE. Captures stop automatically after 30 seconds and can be downloaded as CSV.

No signal generation, slew rate, bounds, transport cadence, or safety behaviour is changed.

Two offline tools are included:

```text
python tools/analyze_p0_funscript.py pulse_frequency.funscript
python tools/analyze_p0_capture.py vector_p0_waveform_capture.csv
```
