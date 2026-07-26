## Step 18A12
- Added Howl Score/Generator source modes, Next activity and Return to score.
- Added Gwendolyn live activity switching actions and generator-aware context.
- Added bounded transition diagnostics while preserving output limits.

## Step 18A11 — Howl Generator Capability Discovery

- Added live Howl activity switching with transition diagnostics.
- Preserved conservative paused loading.
- Added before/after player-state and request-latency reporting.
- Kept power, mute and frequency controls outside the activity switch.

# Step 18A7C.1 — HWL Playback Stop and Responsive Controls

- Added Stop: pause playback and return the loaded Howl source to 0 seconds.
- Kept Pause as pause-in-place.
- Prevented Frequency Range controls from overflowing narrow views.
- Recorded successful live HWL load and playback commissioning.

## Step 18A7B — HWL Script Map integration

- Added compact dual-channel maps for analysed HWL files.
- Added current/upcoming passage context at an arbitrary playhead position.
- Added local map/context APIs and regression tests.
- Preserved Step 18A7C as the verified transfer and playback milestone.

## Step 18A5.3b — Conductor Voice Priority

- Positive reports no longer invite unsolicited control offers.
- Proactive speech prioritises anticipation, reassurance, excitement and earned reinforcement.
- Control language is reserved for explicit adjustment requests.

# Changelog

## Step 18A5.3a — Realtime Latency and Voice Restraint Hotfix

- Increased semantic voice endpoint eagerness from medium to high.
- Added immediate `speech stopped · transcribing` feedback.
- Queued accepted user responses while another response is active instead of provoking an active-response API error.
- Suppressed timeline cues during the opening exchange and while Gwendolyn is already speaking.
- Hardened the dialogue policy against repetitive availability, reassurance and control-menu tails.
- Limited replies to thanks and conversational pauses such as “bear with me” to a few words or silence.
- Added dedicated Step 18A5.3a regression tests.

## Step 18A5.3 — Performance Voice Balance

- Added score-grounded anticipation, earned reinforcement and quieter companionship guidance.
- Suppressed repeated availability and generic reassurance language unless support is requested.
- Delayed Realtime responses until transcription completes.
- Added a local transcript-quality firewall that rejects empty and obviously unreliable speech while preserving concise safety commands.
- Added a visible live microphone input status and level meter.
- Added dedicated Step 18A5.3 regression tests and commissioning notes.

## Step 18A4 — Howl Funscript Playback and Proportional Power Control

- Added direct transfer of the Session Hub funscript to Howl through the documented `load_funscript` endpoint.
- Funscripts are validated locally and always loaded paused; playback remains a separate command.
- Added filename, action-count, duration and loop-state confirmation on the Howl page.
- Replaced fixed ±5 power buttons with per-channel proportional large steps: the smaller of 5 units and 5% of the reported channel limit, rounded to the nearest integer.
- Both-channel large changes apply each channel's independently calculated step.
- Added a permission-governed Gwendolyn capability to load the current Vector funscript into Howl paused.
- Preserved Howl as the authority for T0 interpretation, calibration, power limits and Coyote output.


## Step 18A3 — Gwendolyn Howl Capability Adapter

- Added permission-governed Gwendolyn proposals for the commissioned Howl Android adapter.
- Added bounded mute, playback, power, frequency and paused activity-loading actions.
- Added live Howl status and installed activity identifiers to the realtime session brief.
- Kept all Howl proposals operator-approved during first commissioning.
- Preserved Howl as downstream device and limit authority.
## Step 17A8C — Core Mapping Laboratory

- Added preferred smooth-velocity alpha/beta mapping with fixed radius.
- Added configurable source-speed smoothing and angular acceleration limiting.
- Added position-path and legacy speed-radius comparison modes.
- Applied the mapping laboratory to both circular and directed ABCBA-style paths.
- Added live mapping diagnostics and CSV fields for signed speed, phase and endpoint reflections.

## Step 17A7D.2

- Added detailed WebRTC, ICE, data-channel, remote-audio and realtime API diagnostics.
- Added one controlled automatic reconnect in continue-on-disconnect mode.
- Automatic reconnect does not replay the session opening.
- Improved dropout logging for commissioning.

## Step 17A7D.1

- Start local script-awareness polling when Gwendolyn Live loads.
- Keep local awareness available without an AI connection.
- Preserve explicit sharing and realtime-channel gates for cloud context and spoken cues.

## Step 17A7D

- Added restrained anticipatory guidance driven by the authoritative Script Map clock.
- Added Observe, concise cue and interactive check-in modes.
- Added configurable lead time, cue spacing, meaningful-transition filtering and recent-speech suppression.
- Timeline cues remain advisory and cannot independently change physical output.

## Step 17A7C.1

- Repaired regression by rebasing time-aware Gwendolyn context on the commissioned 17A7B.1a Script Map and clock implementation.
- Preserved automatic script pickup, automatic clock connection, scrolling detail view, overview progress marker, responsive controls, and MPC-HC millisecond conversion.

- Step 17A7B.1a: corrected MPC-HC 1.7.x millisecond clock counters so the Script Map follows the true media position.
# Step 17A7B.1 — Clocked Script Map Polish

- Automatic Session Hub script loading and MPC-HC clock connection.
- Separate-tab Script Map navigation.
- Clock-driven overview progress and scrolling detailed score.
- Responsive clock controls and reliable initial graph rendering.

# Step 17A7B — Direct Media Clock

- Added direct MPC-HC web-interface polling through a local Vector adapter.
- Added authoritative media position, duration, play/pause state and media path to Script Map.
- Added 4 Hz live playhead following, seek/pause recovery and visible stale-clock fallback.
- Preserved the manual playhead as an offline fallback and kept the feature read-only.

# Step 17A4.1a — Live Connection Hotfix

- Fixed a rendered JavaScript newline escaping fault that prevented the Gwendolyn Live page from completing startup.
- Restored Vector status polling and the Connect live voice button handler.
- Added a rendered-page JavaScript syntax regression test.

# Step 17A4.1 — Session Context and Privacy Foundation

- Added explicit session outcome intent, including Resolved with ramp-down.
- Added lightweight dialogue-derived user-state reporting without treating heart rate or silence as consent.
- Added local-log enable/disable, open-folder, and delete-current-log controls.
- Replaced identifying log filenames with random local session IDs and excluded exact spoken dialogue from technical logs.

# Step 17A1 — Gwendolyn Continuity Foundation

- Added private relationship profile, approved acting notes and bounded factual session summaries.
- Added a compact session passport to each new Gwendolyn realtime connection.
- Added Session Hub continuity review controls.
- Kept continuity outside reusable session packages and disabled raw transcript storage.

## Step 17A — Session Definition Foundation
- Added portable, versioned session definition schema v2.
- Added validation, v1 migration, objectives, starting state, permissions and narrative phases.
- Added an example Texture Recognition Trial definition.
- Added MFP-to-Vector configuration guidance to Quick Start.

## Step 16E1 — Terminal Action Isolation and Validation Cleanup

- Isolates safe stop/hold actions from accidental compound proposals.
- Clears terminal validation failures from the active proposal panel while retaining event-log evidence.
- Strengthens realtime instructions around conversational closings.

## Step 16E — Timed Texture Improvisation

- Added bounded timed texture improvisation with 15–300 second duration.
- Added bounded 5–90 second change intervals, recent-choice avoidance, optional same-intensity-band filtering, quiet/announced mode, stop action, and event logging.
- Vector owns the timer and sequence; Gwendolyn proposes the plan.
- No signal-generation changes.

## Step 16D1 — Proposal Lifecycle and VR Approval Controls

- Failed proposals now terminate and clear automatically.
- VR Control gains contextual Approve and Reject controls.
- Pending proposal state is shared safely across same-origin tabs.
- Completed, failed, and rejected proposals no longer block subsequent commands.


## Step 16D — Guided Rehearsal Memory and Continuity

- Added bounded recent movement, texture and performance-event memory.
- Added previous-movement and undo-last-texture actions.
- Added recent-choice avoidance for same-intensity variety requests.
- Clarified conversational pause language versus physical Hold commands.
- No signal-engine changes.
## Step 16C1 — True Current-State Relative Actions

- Made spoken Volume and texture comparisons apply as bounded deltas from the current live state.
- Preserved baseline-referenced behaviour for direct named Texture Library selection.
- Added before/after values to commissioning summaries.
- No signal-generation changes.

## Step 16A2 — Source-Aware Gwendolyn and Live Geometry

- Added source-independent Haptic Library movement actions for Gwendolyn.
- Top Focus, Base Focus, Full Sweep, Near Circle, and Circle now work while MFP or Darling is active.
- Kept Darling waveform, tempo, and position commands restricted to the Darling source.
- Added an authoritative geometry revision so Vector refreshes its path display after external actions.
- No signal-generation changes.

## Step 16A1 — Single Gwendolyn Session Lock

- Enforced one realtime Gwendolyn voice owner per Vector instance.
- Added observer mode and explicit cross-tab takeover.
- Added server-side ownership checks for realtime WebRTC session creation.
- Added lease expiry and unload/disconnect release handling.
- Kept automatic proposal execution disabled by default.

## Step 15E1 — Interface Consistency Pass

- Added detailed Texture Patterns beside Texture Library on Vector.
- Unified Gwendolyn Live navigation, panels, buttons, spacing, and status indicators with Vector and VR.
- No signal-engine changes.

## Step 15E — Texture Pattern Foundation

- Added independent texture-pattern sequencing and VR status indicators.
- Added Build, Breathe, Contrast, and Sustain factory texture patterns.
- Preserved the existing signal engine and independent movement/texture layers.

## Step 15D1 — Texture Library Response Repair

- Registered the Texture Library API routes omitted from Step 15D.
- Added endpoint JSON-response coverage and accurate control-data error wording.
- No signal-path changes.

## Step 15D — Texture Vocabulary Lab

- Added formal factory/custom Texture Library in Vector and VR Control.
- Added custom texture capture and deletion.
- Moved Session Hub pre-flight safety card to the top.
- No signal-engine changes.

## Step 15C2 — Session Calibration Pre-flight

- Added current-session safety and calibration acknowledgements in Session Hub.
- Combined session launch is enabled only after all four checks are confirmed.
- New sessions start with a centred Volume operator window of 20–80%.
- Signal generation and safety override behaviour are unchanged.

## Step 15C — Intensity and Novelty Model
- Added first-principles performance metadata and VR ordering without changing the signal engine.
- Added a read-only performance-model API for future Gwendolyn conduction.

## Step 15B — Dedicated VR Performance Tab
- Added a separate VR performance route with large navigation, read-only output, haptic tiles, texture tiles, and Hard Neutral.
- Removed the embedded reduced VR panel from the detailed Vector page.

## Step 15A — Performance Interface Foundation

- Added generic Video Player settings and launch labels to Session Hub.
- Added ReStim calibration pre-flight guidance.
- Added direct-start Haptic Library selection.
- Added a large-button VR Control panel over existing bounded actions.
- Preserved signal, scene, pattern, articulation and handover behaviour.

## Step 14I — Visual Polish and Safe Defaults

- Indented and aligned the Haptic Library panel and entries.
- Enabled Smooth source handover by default.
- No signal-path or haptic-engine behaviour changes.

## Step 14G — Haptic Library Initialisation Repair

- Populate the Haptic Library on control-panel startup.
- Refresh library state every two seconds without replacing a valid selection.
- Prevent empty Start requests from being submitted as unknown patterns.
- Retain the indented flat list and rate-matched source handover.

## Step 14F — Indented Flat Haptic Library

- Shifted the permanent Haptic Library list 12 px to the right.
- Flattened scene and pattern entries into ordinary native options with explicit labels and colours.
- Removed optgroup rendering from the library list to avoid browser/theme display issues.

## Step 14E — Permanently Visible Haptic Library

- Replaced the failed expanding Haptic Library disclosure with a permanently visible grouped list.
- Removed all triangle, popup and collapsed-panel behaviour from library selection.
- Retained unified scene/pattern execution, explicit Start, and optional double-click Start.
- Retained velocity-matched MFP/Darling handover and Darling frequency readout.

## Step 14D
- Replaced clipped Haptic Library select with an in-flow expanding picker.
- Darling frequency display now follows the matched source-handover rate.

## Step 14A — Haptic Pattern Foundation

- Added a compact Pattern Conductor above the validated Haptic Scene library.
- Added Explore, Narrow and Widen, and Orbit factory patterns.
- Patterns sequence existing scenes with bounded hold and transition durations.
- Added Start, Stop, Next scene and repeat-count controls.
- Pattern cancellation leaves the current scene active; Hard Neutral and operator limits remain authoritative.

- Step 13K: repaired the Haptic Scene selector so live polling preserves the user-selected scene until Apply.
## Step 13J — Haptic Scene Foundation
- Added five factory haptic scenes and custom scene save/apply/delete.
- Scene snapshots include path geometry, scaling windows, enabled axes and articulation profiles.
- Added transition-duration control; existing deterministic governors remain authoritative.
- Pattern sequencing deliberately deferred.

## Step 13H — Handedness Calibration

- Corrected B/C handedness internally so ReStim Mirror can remain unticked.
- Preserved circular direction and Reverse semantics.

## Haptic Vocabulary Lab Step 13F

- Repaired Darling frequency control and changed its compact readout to Hz.
- Unified Alpha/Beta display and generator coordinates with A top, B lower-left, C lower-right.
- Repaired circular-console handle dragging.
- Kept Reverse exclusive to continuous circular motion.

# Changelog

## Step 18A5.3a — Realtime Latency and Voice Restraint Hotfix

- Increased semantic voice endpoint eagerness from medium to high.
- Added immediate `speech stopped · transcribing` feedback.
- Queued accepted user responses while another response is active instead of provoking an active-response API error.
- Suppressed timeline cues during the opening exchange and while Gwendolyn is already speaking.
- Hardened the dialogue policy against repetitive availability, reassurance and control-menu tails.
- Limited replies to thanks and conversational pauses such as “bear with me” to a few words or silence.
- Added dedicated Step 18A5.3a regression tests.

## Step 13E — Alpha/Beta calibration and Darling control repair

- Removed lagging live position telemetry from the motion console.
- Rotated the static range display by 180 degrees.
- Added reversible continuous circular motion.
- Repaired compact Darling Sine/Triangle Start, Stop, Slower and Faster controls.
- Dry Run now supports a real running preview while downstream remains neutral.

## Step 13D — ReStim display calibration

- Rotated the advisory Alpha/Beta live indicator into ReStim's displayed coordinate convention.
- Smoothed browser presentation between status samples.
- Added a Show live position switch.
- No signal-generation or hardware-output algorithms changed.

## Step 13C — Alpha/Beta Motion Console

- Circular path UI with draggable arc endpoints and live position.
- Full-circle mode disables arc endpoints.
- Fixed articulation/path UI runtime failure.
- Darling consolidated into Vector navigation.

# Session Hub Step 1

- Added local application-path configuration and validation.
- Added reusable session packages for media, funscript and companion context.
- Added funscript parsing, action counts and duration reporting.
- Added a non-controlling readiness dashboard.
- Kept all Step 12A signal, motion, conversational and safety behaviour unchanged.


## Step 12A — Gwendolyn completion hotfix

- Fixed undefined `resultLabel` / `resultSummary` references after successful bounded execution.
- Prevented completed actions from being incorrectly shown as failed and retryable.
- Added browser-page regression coverage for the completion payload.

# Changelog

## Step 18A5.3a — Realtime Latency and Voice Restraint Hotfix

- Increased semantic voice endpoint eagerness from medium to high.
- Added immediate `speech stopped · transcribing` feedback.
- Queued accepted user responses while another response is active instead of provoking an active-response API error.
- Suppressed timeline cues during the opening exchange and while Gwendolyn is already speaking.
- Hardened the dialogue policy against repetitive availability, reassurance and control-menu tails.
- Limited replies to thanks and conversational pauses such as “bear with me” to a few words or silence.
- Added dedicated Step 18A5.3a regression tests.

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

## Step 18A5.3a — Realtime Latency and Voice Restraint Hotfix

- Increased semantic voice endpoint eagerness from medium to high.
- Added immediate `speech stopped · transcribing` feedback.
- Queued accepted user responses while another response is active instead of provoking an active-response API error.
- Suppressed timeline cues during the opening exchange and while Gwendolyn is already speaking.
- Hardened the dialogue policy against repetitive availability, reassurance and control-menu tails.
- Limited replies to thanks and conversational pauses such as “bear with me” to a few words or silence.
- Added dedicated Step 18A5.3a regression tests.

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


## Haptic Vocabulary Lab Step 13B

- Added true geometric Circle motion for Darling alpha/beta output.
- Added attenuation-only fixed response curves for V0, C0, P0, P1 and P3.
- Preserved operator minimums by shaping only the dynamic component above each minimum.
- Added browser controls for selecting an articulation curve per axis.
- Retained Session Hub Step 2 launch dashboard and all established safety behaviour.

## Step 13G — Source consolidation and path calibration
- Removed visible Darling navigation from Session Hub and legacy navigation.
- Made MFP-to-Darling source selection deterministic and immune to stale running state.
- Calibrated A/B/C sub-range mapping so A-B, B-C and A-C match ReStim.
- Preserved continuous-circle direction reversal and all articulation behaviour.

## Step 13I — Directed arc model
- Reinterprets Alpha/Beta controls as arc start plus directed arc length.
- Supports oscillating paths through 360°, including travel beyond C toward A.
- Keeps continuous circular rotation separate.

## Step 14B — Unified Haptic Library
- Unified scenes and patterns in one operator-facing library.
- Added optional smooth MFP/Darling handover with bounded duration and volume hold.

## Step 14C — Library Repair and Rate-Matched Handover

- Repaired the Haptic Library dropdown by replacing clipped grouped options with reliable native options.
- Changed source transition from a long operator-set crossfade to an automatic short bridge.
- Added MFP cycle-rate estimation and Darling frequency, direction and phase alignment before handover.
- Retained constant-volume bridge behaviour and existing safety authority.

## Step 14H — Haptic Library Metadata Repair
- Fixed `sceneFactory is not defined` when changing Haptic Library selection.
- Corrected scene summary metadata to use stored path range fields.
- Added safe summary fallbacks to prevent `undefined` labels.

## Step 15B1 — VR Performance Corrections
- Fixed simultaneous scene/pattern highlighting on the VR page.
- Fixed Top Focus and Base Focus arc rendering by using directed path length semantics.
- Added a VR-sized Return to baseline texture tile.

## Step 15C1 — Visible Intensity & Novelty
- Repaired the missing VR performance-model fetch so tile metadata is actually rendered.
- Added visible tile labels and a read-only detailed Vector summary.
- Signal behaviour unchanged.

## Step 15D2 — Independent Active-State Highlighting
- Kept the active Haptic Library tile latched while changing Texture Library characters.
- Removed the unnecessary full tile-library rebuild from the texture apply path.
- Preserved independent movement and texture visual state.

## Step 16A — Gwendolyn Live and Heart-Rate Foundation
- Added configurable live-session opening and wait-for-start lifecycle.
- Added observational BLE heart-rate telemetry with freshness, trend, and logging.
- Heart rate cannot drive Vector output in this milestone.

## Step 16B — Telemetry and Command Disambiguation
- Added authoritative live library/state context for Gwendolyn.
- Added bounded movement-pattern and texture-pattern actions.
- Exact named matches now take precedence over semantic approximation.
- Added resolved-target event logging and shorter confirmations.

## Step 16C — Bounded Relative Performance Actions

- Added source-aware relative actions for hold, next movement, next texture, and increased novelty without increasing the model intensity band.
- Mapped stronger/softer to bounded Volume steps while keeping source tempo changes Darling-only.
- Preserved deterministic validation, Hard Neutral, approvals and event logging.

## Step 16C2 — Direction Control and Compact Libraries
- Added bounded circular direction reversal for Gwendolyn.
- Condensed the three Vector libraries into a responsive side-by-side layout.

## Step 17A3 — Delegated Conduction and Connection Resilience

- Added explicit delegated-conduction mode for calm, bounded Gwendolyn initiative.
- Added audible connect/disconnect tones.
- Added continue-current-state and Hard-Neutral voice-loss fallbacks.
- Preserved permanent local safety authority and bounded-action enforcement.

## Step 17A4 — Readiness, Rhythmic Control and Session Logging

- Fixed Session Hub readiness when Vector is already running but no launcher path is configured.
- Added bounded Original, Half Time and Double Time modes for live MFP input while preserving segment endpoints and the media clock.
- Added Gwendolyn rhythmic-mode actions and live rhythm context.
- Added automatic full-session text logging plus Copy Log and Export Log File controls.
- Increased the in-page event history from 40 to 2,000 entries.

## Step 17A8A — Native Funscript Playback
- Added a native local funscript input source alongside MFP and Darling.
- Uses the Session Hub funscript and authoritative MPC-HC timestamp.
- Interpolates script position locally and feeds the existing Vector transformation pipeline.
- Freezes on pause, stale clock or clock loss.
- Preserves smooth source handover, Hard Neutral and MFP fallback.

## Step 18A2 — Howl Manual Control

- Added bounded manual mute, playback, seek, power-trim and frequency-range controls for Howl.
- Added discovery and paused loading of Howl's installed activity library.
- Preserved Howl as the downstream device and power-limit authority.
- Kept all Gwendolyn/AI execution disabled for the adapter pending manual commissioning.

## Step 18A5
- Added platform-aware Session Hub, Howl clock following, adapter-specific safety checks, and platform-limited Gwendolyn context.

## Step 18A5.1
- Fixed Howl mirror clock publishing T0 position instead of elapsed seconds.
- Added authoritative/stale clock guards and clock source/age display.

## Step 18A6 — HWL Library Foundation

- Added local-first indexing of one or more HWL folders.
- Added recursive `.hwl` discovery, SHA-256 fingerprints, moved/missing-file status and search.
- Added favourite and exclude-from-curation controls.
- Added a new HWL library panel to the Howl adapter page.
- Added schema-versioned local metadata storage.
- Recorded the parallel roadmap: HWL engineering, continuing voice/persona commissioning, Windows consolidation, then Android.

## Step 18A7A — HWL Binary Reader and Factual Profiler

- Added strict `YEAHBOI!` HWL parsing at 40 frames per second.
- Added factual dual-channel amplitude/frequency statistics and passage summaries.
- Added per-file and batch analysis controls to the local HWL library.
- Persisted profiles locally and invalidate them when source files change.


## Step 18A7A.1 — Howl Page Layout Consolidation

- Promoted the HWL library to a full-width primary Howl workspace.
- Added a taller scrollable table with sticky headings and stable profile columns.
- Separated immediate manual device operation from secondary sources, synchronisation and permissions.
- Added responsive layouts for desktop, narrow remote desktop and handheld use.
- Preserved all Step 18A7A profiling behaviour and local metadata.

## Step 18A7B.1 — HWL map timeline alignment
- Aligned the blue position timeline with the full plotted HWL script span.
- Added proportional progress fill using the same authoritative duration as the canvas playhead.

## Step 18A7C — Verified HWL Playback and Live Script Map Clock

- Added paused transfer of indexed HWL files through Howl's documented `load_hwl` API.
- Added Base64 binary transport, local format/size validation and returned-duration verification.
- Added Load paused actions in the library and HWL map.
- Added live map playhead following from Howl's authoritative player clock.
- Added HWL-backed `/api/script-context` for live Gwendolyn passage awareness.
- Preserved manual playback authority, platform firewall and local-only file handling.

## Step 18A8 — Curated Challenge Sessions

- Added transparent bounded selection from present, analysed, non-excluded HWL files.
- Added duration, challenge, novelty and favourite-bias preferences.
- Added factual challenge scoring, candidate rationale and map preview.
- Added paused curated load and local selection-history tracking.
- Playback, mute, power and frequency remain unchanged until deliberately commanded.

## Step 18A9 — Persona Profiles
- Added five delivery presets and a custom profile to Gwendolyn Live.
- Added six bounded delivery dimensions: warmth, talkativeness, directiveness, playfulness, earned praise and anticipation.
- Persisted the selected profile locally in the browser.
- Enforced that persona affects language and timing only, never safety, platform authority, limits or tool permissions.


## Step 18A10 — Howl Transformation Library
Implemented non-destructive HWL interpretation recipes, fixed-duration rhythmic phrasing, transformed preview and paused load. Original files and hardware authority remain unchanged.

## Step 18A13 — Howl Scene Conductor
- Added named generator scenes, timed holds, next/stay/replay controls, transition history and structured local commissioning logs.

## Step 18A13.1 — Unified Live Source Loading and Log Repair

- Consolidated HWL, transformed HWL, activities and Vector funscript controls under one **Load** operation.
- Load now preserves playing versus paused/stopped transport state.
- Removed redundant **Switch live** wording from the Howl interface.
- Added source-transition records for loaded HWL, transformed HWL and funscripts.
- Repaired commissioning JSONL persistence and returned the confirmed file path.
- Added the visible log path and **Open log folder** control.
- Validation: 533 tests passed.

## Step 18A13.2 — Source-Aware Return and Verified Logging

- Return to score now restores HWL, transformed HWL or Vector funscript sources.
- Remembered score state includes source identity, recipe where applicable, position, loop and transport state.
- The Howl page displays the exact return target.
- Every source transition is durably logged automatically.
- Manual perceptual observations remain available in the same JSONL record stream.

## Step 18A13.3 — Authoritative Clock Alignment on Source Load

- Video-linked funscripts now adopt the fresh authoritative session position at load time.
- Authoritative play/pause state governs the initial Howl funscript transport when available.
- Load requests include the target position and are followed by an explicit compatibility seek.
- Transition logs now record requested, applied and confirmed positions plus clock source and age.
- Positions beyond the funscript duration are clamped visibly instead of restarting at zero.
- Validation: 539 tests passed.

## Step 18A14 — Unified Performance Conductor
- Added one platform-neutral active-performance descriptor for scored and generated sources.
- Added unified reporting of source identity, transport, clock, transformation, return target and context provider.
- Added an Active Performance panel to the Howl page.
- Added a formal mixed-source commissioning matrix.

## Step 18A14.1
- Added live UPC state refresh and immediate refresh after funscript loading.
- Added authoritative funscript re-synchronisation before Hard Neutral release.
- Added fail-safe resume blocking when clock alignment cannot be confirmed.

## Step 18A14.2 — Live UPC and Verified Stop Resume
- Repaired UPC GET endpoint binding and added visible non-JSON diagnostics.
- Re-synchronised active funscripts to the authoritative clock on Play after Stop/reset.
- Added stop-resume commissioning records and regression tests.


## Step 18B1 — Windows Interface Consolidation and Safe Defaults

- Added Gwendolyn visual identity and design tokens to the Howl workspace.
- Added compact Now Playing presentation and progressive disclosure for permissions.
- Fixed Howl permission persistence payload (`key`, not `capability`).
- Defaulted missing Howl permission values to Approved.

## Step 18B1.1
- Refined the Howl workspace: compact three-row file viewport, merged live/performance status, proportional frequency actions, challenge/access grouping, and hidden provisional scene-conductor UI.


## Step 18B1.2

- Composed transport, position and channel limits into one operational column.
- Positioned Active Performance beside live operation.
- Flattened session-clock and Gwendolyn-access information.
- Compacted source control rows and guidance text.
- Added singleton browser workspace targets so existing tabs are reused.

## Step 18B1.3 — Progressive Disclosure and Source Workspace

- Compact everyday Howl workspace.
- Collapse connection, library, transformation and secondary source tools until needed.
- Keep live operation and Gwendolyn access visible.
- Preserve all existing source, clock, transformation and permission controls.

## Step 18B2A — Welcome and Guided Quick Start
- Added embedded `/welcome` landing page and four-step first-run guide.
- Added live local readiness summary and direct workspace launch links.
- Added persistent startup-display preference and onboarding completion state.
- Packaged startup now respects the Quick Start preference.

## Step 18C1 — Gwendolyn–Howl Capability Contract
- Added a live machine-readable Howl state and command manifest.
- Added permission-aware, availability-aware command execution with structured confirmation.
- Added native transport, source, bounded power and 10% frequency commands.
- Marked HWL transformation delegation explicitly manual-only pending commissioning.

## Step 18C1.1 — Vector pipeline and launcher repair

- Fixed stale JavaScript references left after removing the Operating Mode control.
- Restored Script Hub alpha/beta/volume transmission to ReStim.
- Prevented an old Howl platform selection from silently neutralising manual Vector output.
- Made explicit ReStim launch persist the Vector platform.
- Added source-aware output-pipeline status.

## v0.9.0-beta.1 — 2026-07-26

- Prepared the first open community beta.
- Replaced personal names and development paths with generic public defaults.
- Added public-beta README, privacy guidance, supported configurations and Gwendolyn activity guide.
- Added compatibility and session-behaviour issue templates.
- Added Windows GitHub Actions test workflow.
- Retained the commissioned Step 18C1.1 Vector pipeline and launcher repair baseline.
