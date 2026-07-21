
## Step 12A — Gwendolyn completion hotfix

- Fixed undefined `resultLabel` / `resultSummary` references after successful bounded execution.
- Prevented completed actions from being incorrectly shown as failed and retryable.
- Added browser-page regression coverage for the completion payload.

# Changelog

## Darling Step 12 — Coordinated Actions and Visual Unification

- Added ordered one-or-two-action proposals to Gwendolyn Live.
- Added local compatibility validation before any compound request executes.
- Rejected duplicate, conflicting, same-dimension, historical and over-complex combinations.
- Preserved short, cheerful completion acknowledgements after confirmed execution.
- Restyled Darling motion presets to share Vector's visual hierarchy and selected-state language.
- Preserved all source selection, dry-run/live arming, transition governing and Hard Neutral boundaries.
- 238 tests passed.

## Darling Step 11 — Gwendolyn Action Contract and Operator Housekeeping

- Added a bounded Gwendolyn-to-Darling action contract.
- Added strict motion-language matching with ambiguity rejection.
- Extended Gwendolyn Live and structured AI proposals to Darling motion actions.
- Added a prominent controlled Start/Stop panel.
- Collapsed motion limits, Motion Block and Offline Motion Trace for normal operation.
- Preserved Vector Hard Neutral, source selection, dry-run/live arming and all physical limits.
- 232 tests passed.

## Darling Step 10 — Transition Governor and Interface Simplification

- Added a dedicated 0.35 units/s, 1.50 units/s² preset-transition governor.
- Preserved live tempo and intensity through governed waveform and position handoffs.
- Prevented handoff travel from producing high-speed Vector volume spikes.
- Simplified Vector source controls and removed duplicate module launches.
- Grouped manual controls into volume, texture, and history/baseline sections.
- Simplified the Darling page hierarchy while retaining safety-state visibility.
- Added Step 10 regression tests; 228 tests pass.

## Darling Step 9 — Expressive Motion Continuity

- Preserves live tempo and intensity across waveform and position changes.
- Adds proportional Faster/Slower and rapid Much Faster/Much Slower controls.
- Adds more strongly focused base and top position landmarks.
- Adds Motion/Crossover/Intensity tempo perception indication.
- Retains physical-limit clamping and all established Vector safety behaviour.
- 225 automated tests passing.


## Darling Step 8 — Continuous Tempo and Intensity

- Added additive continuous tempo and intensity targets.
- Added approximately three-second target ramps without waveform restarts.
- Added physical-limit-derived tempo ceilings.
- Added controlled zero-tempo endpoint settlement and safe restart.
- Added current/target readouts to the Darling interface.
- Retained motion-linked volume equalisation and all Vector safety boundaries.
- Expanded the automated suite to 220 passing tests.


## Post-Audit Baseline

- Consolidated the throughput audit into fixed, proven defaults.
- Removed response-test and waveform-capture controls from the normal operator interface.
- Retained live per-axis output meters and true range scaling.
- Made Output ranges and Gwendolyn control collapsible.
- Kept Diagnostics collapsed for optional troubleshooting.
# Throughput Audit Step 11

- Added isolated P1 response and waveform-fidelity audit controls.
- Added P1 20/50/100%/s selectable slew limits with pending-selection race protection.
- Added P1 step timing diagnostics and downloadable 30-second CSV capture.
- Left P3 and existing output behaviour unchanged.

## 0.1.0 RC1d

- Keeps the operator interface open when ReStim is unavailable.
- Retries ReStim every five seconds and reconnects automatically.
- Allows safe exit while disconnected.
- Prevents duplicate browser tabs during reconnects.


## 0.1.0-rc1c

- Fixed packaged startup crash caused by duplicate BooleanOptionalAction option strings.
- Packaged executable still defaults to live mode and browser opening.
- Added regression coverage for both positive and generated negative CLI flags.
# Changelog

## 0.1.0 RC1d — 2026-07-19

- Packaged Windows executable now starts in live mode and opens the control panel by default.
- Source execution remains non-live unless `--live` is supplied.
- Added `--no-live` and `--no-open-browser` overrides for diagnostics and development.

- First clean public source release candidate.
- Live single-axis MFP input converted to Alpha/Beta plus V0, C0, P0, P1 and P3.
- Compact ReStim-inspired operator interface.
- Independent axis ownership and ranges.
- Hard Neutral, explicit Resume and neutral-first safe exit.
- Input inversion.
- Volume damping and output-axis slew limiting.
- Hold-to-trim range controls.
- Logging off by default.
- Event-driven, debounced console status.
- Removed historical milestone modules, caches, benchmark datasets and obsolete `MIN ALL` endpoint from the release tree.
### Build recipe correction

- Fixed PyInstaller source-path resolution when the spec file is inside `packaging`.
- Added a dedicated executable entry point.
- Windows build now bundles release documentation and licence notices into `dist\ReStimVector`.

