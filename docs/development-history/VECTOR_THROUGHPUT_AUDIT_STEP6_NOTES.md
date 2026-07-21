# Vector Throughput Audit Step 6 — Aligned P0 Generation Capture

This passive audit build extends the P0 CSV capture with:

- estimated MFP script time reconstructed from incoming command durations;
- MFP command count;
- L0 position;
- normalised speed;
- P0 shaped activity before the long-release damping stage;
- P0 slow activity after the damping stage;
- generated P0, transmitted P0 and tracking error.

The estimate resets whenever the first MFP client reconnects. For direct alignment with an offline funscript, reconnect MFP and play from the beginning without seeking before capturing. If playback starts mid-file or is seeked, the estimate is relative to that connection rather than the media file's absolute timestamp.

No output generation, slew, bounds or safety behaviour is changed.
