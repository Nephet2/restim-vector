# Step 18A7A — HWL Binary Reader and Factual Profiler

## Scope

Step 18A7A establishes evidence-based reading and profiling of local HWL files.
The implementation was derived from five files supplied from five different authors.

## Observed common format

- eight-byte ASCII magic header: `YEAHBOI!`
- fixed 16-byte frames
- four little-endian IEEE-754 float32 values per frame
- field order: amplitude A, amplitude B, frequency A, frequency B
- implicit sample rate: 40 frames per second

## Added capability

- strict header and frame-length validation
- finite-value checks and warnings for values outside the expected 0–1 range
- duration and sample-count calculation
- per-channel min, max, mean, RMS and mean change
- amplitude and frequency channel similarity
- quiet and high-amplitude fractions
- transition density and factual variability label
- ten-second passage windows merged into a compact factual timeline
- per-file and analyse-all controls in the local HWL library
- persistent local profiles invalidated when source files change

## Boundary

The profiler describes file structure. It does not claim subjective intensity,
quality or suitability, and Step 18A7A does not yet transfer arbitrary library
files into Howl. Script Map integration and verified playback follow separately.
