# Vector Throughput Audit Step 9

- C0 slew default changed from 20%/s to 100%/s, based on full-chain perceptual testing.
- Added passive 30-second C0 waveform capture with generated/transmitted comparison and limiter-intervention metrics.
- C0 capture CSV includes reconstructed script time and all three internal C0 candidate models.
- P0 remains at 0.10 s release and 100%/s final slew.
- No P1/P3 defaults changed yet; they remain the next audit targets.
