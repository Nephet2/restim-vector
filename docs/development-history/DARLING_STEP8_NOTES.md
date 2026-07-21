# Darling Step 8 — Continuous Tempo and Intensity

## Summary

Step 8 replaces fixed tempo and intensity destinations in the Darling operator interface with bounded, additive continuous controls while preserving the established Vector mapping engine and safety architecture.

## New behaviour

- **Slower / Faster** adjust the current tempo target by 10 percentage points per press.
- **Gentler / Firmer** adjust the current intensity target by 10 percentage points per press.
- Repeated commands accumulate.
- A command received during an active ramp updates the target without restarting the waveform or producing a step change.
- Each newly selected target is approached over approximately three seconds.
- Current and target tempo and intensity are shown live in the Darling interface.
- The current physical tempo ceiling is shown and is derived from waveform, amplitude, maximum speed and maximum acceleration.
- **Stop motion** ramps tempo to zero, then settles at the nearest safe motion endpoint.
- A subsequent Faster command restarts the selected waveform from that endpoint.
- Intensity can reach zero, reducing motion amplitude to zero without changing Vector's texture engine.
- Motion-linked volume equalisation remains active and bounded.

## Preserved behaviour

- Exclusive MFP/Darling source switching.
- Darling dry-run selection and explicit live enable.
- Hard Neutral disarms Darling live output.
- Resume does not restart or re-arm Darling.
- Sine and acceleration-limited Triangle motion.
- Full, Focus on base and Focus on top position choices.
- Baseline capture, baseline return, repeat and back-one-step controls.
- Existing Step 1–7 compatibility hooks and tests.
- Vector signal mapping defaults and engine behaviour.

## Verification

- Python compilation passed.
- Browser JavaScript syntax checks passed.
- **220 automated tests passed.**

## Commissioning focus

First test in Darling dry-run mode. Observe the trace and Vector alpha/beta preview while applying repeated Slower/Faster and Gentler/Firmer commands. Particular subjective checks are the three-second ramp character, the endpoint settlement after Stop motion, restart character, and whether volume equalisation remains perceptually natural across intensity and position changes.
