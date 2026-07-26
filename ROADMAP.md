## Step 18A12 — Howl Live Conductor — implemented, awaiting commissioning

Next: commission score → generator → score continuity, then define the platform-neutral transformation and multi-axis synthesis architecture before Windows consolidation.

## Active — Step 18A11: Howl Generator Capability Discovery

Commission activity-to-activity and score-to-activity continuity, then decide whether Howl activities can underpin live Darling/Gwendolyn conduction.

# Gwendolyn Product Roadmap

Last updated: 25 July 2026

This is a living roadmap. It records intended direction rather than promising fixed delivery dates. Each completed build should update this file and move implemented detail into the relevant milestone notes and `CHANGELOG.md`.

## Guiding product direction

Gwendolyn is a platform-neutral intelligent session conductor. Hardware and playback systems sit beneath it as bounded execution adapters.

The roadmap has three main horizons:

1. Complete and consolidate the Windows product.
2. Expand Howl from a control adapter into a script-aware session instrument.
3. Build a portable Android edition centred initially on Howl / Coyote.

---

## Horizon 1 — Complete the Windows product

### Step 18A5.3a — Performance Voice Balance

Status: **Implemented — awaiting commissioning**

Objectives:

- reduce repeated reassurance and service-style availability phrases;
- favour passage-aware anticipation;
- add earned positive reinforcement;
- use challenge-oriented phrasing only when supported by Script Map;
- allow silence after a successful comment;
- suppress repeated “I’m here if you need me” language unless support was requested;
- reject empty or low-confidence transcripts;
- add a visible microphone/input indicator;
- preserve strict platform-aware command resolution.

Commissioning should cover both ReStim / Vector and Howl / Coyote.

### Windows consolidation and product rename

Status: **Planned after voice balance is commissioned**

Objectives:

- promote **Gwendolyn** to the product name;
- retain **Vector** as the ReStim / FOCStim adapter;
- update browser titles, page headings, launchers and navigation;
- update package naming and release terminology;
- introduce configuration-directory migration so existing settings survive;
- align README, Quick Start, architecture and release documentation;
- update versioning so package version and milestone state agree;
- produce a clean Windows commissioning release.

### Windows usability and release polish

Status: **Planned**

Candidate work:

- confirm Session Hub reliably launches or detects required applications;
- improve small-tablet and remote-desktop usability;
- improve microphone selection and diagnostics;
- simplify the operational interface without removing advanced capability;
- standardise launch receipts, session logs and recovery messages;
- complete public/private naming and privacy review.

---

## Horizon 2 — Script-aware Howl and curated sessions

### Step 18A7A.1 — Howl Page Layout Consolidation

Status: **Complete**

- promoted the HWL library to the primary Howl workspace;
- preserved the factual profiler after 29-file, zero-failure commissioning;
- separated immediate device controls from secondary integration tools;
- prepared the page for selected-file Script Map detail.

### Step 18A7B — HWL Script Map integration

Status: **Complete**

Objectives:

- use an analysed HWL file as a Script Map source;
- expose current and upcoming HWL passages against the authoritative session clock;
- add a selected-file detail surface without crowding the library table;
- keep all interpretation factual before challenge curation is introduced.


### Step 18A7C.1 — Verified HWL playback and live clock

Status: **Implemented — awaiting commissioning**

- transfer selected indexed HWL files to Howl through the documented `load_hwl` API;
- load paused and require a separate Play action;
- verify returned duration and source identity;
- follow Howl's authoritative player clock in the HWL map;
- expose current and upcoming HWL passages to Gwendolyn;
- preserve the platform firewall and Howl's downstream limit authority.

Commissioning should verify load, play, pause, seek, map movement and live Gwendolyn context.

### Step 18A8 — Curated Challenge Sessions

Status: **Next after Step 18A7C commissioning**

Build bounded local selection from analysed, non-excluded HWL files using duration, familiarity, novelty, progression, variability and declared challenge boundaries. Selection should be explainable and always load paused before the user begins.

### HWL library indexing

Status: **Planned**

Objectives:

- scan user-approved local `.hwl` libraries;
- store local metadata and file identity;
- support tags, favourites, exclusions and history;
- preserve privacy-first local storage.

### HWL analysis / profiling

Status: **Planned**

Build an analysis layer analogous to funscript profiling. Candidate characteristics include:

- duration;
- channel relationships;
- power and frequency progression;
- calm, building, sustained, recovery and challenge regions;
- transition density;
- novelty and estimated difficulty;
- suitable narration density;
- compatibility with Session Hub and Script Map timing.

Research is required before assuming every HWL file exposes identical analyzable information.

### Curated Choice Sessions

Status: **Planned**

Gwendolyn should be able to choose from an approved local library according to user-defined boundaries such as:

- target duration;
- familiar versus novel material;
- desired challenge;
- intensity ceiling;
- narration density;
- calm, varied or demanding progression.

A curated session may include:

1. bounded local selection;
2. a concise introduction to the session character;
3. script-aware playback and anticipation;
4. permitted live adjustments;
5. end-of-session review;
6. local continuity notes for future choices.

The Challenge model should provide bounded novelty, not unbounded escalation.

---

## Horizon 3 — Android edition

Status: **Future, after Windows architecture is stable**

The Android edition should not be a compressed desktop interface. Its first useful form should be a portable Gwendolyn + Howl / Coyote product suitable for travel.

Initial scope:

- Coyote / Howl connectivity;
- local HWL library management and playback;
- HWL analysis and Script Map context;
- Gwendolyn Live voice;
- Session Hub adapted for phone and small tablet;
- curated sessions;
- local configuration and privacy;
- robust Bluetooth and connection recovery;
- touch-first controls and clear status indicators.

Platform-neutral code to separate before Android work:

- session definitions;
- capability and permission model;
- Script Map;
- HWL profiling;
- challenge and curation policy;
- dialogue policy;
- session continuity;
- orchestration contracts between Gwendolyn and adapters.

Windows-specific launch, process control, audio routing and UI code should remain behind platform interfaces.

---

## Longer-term candidates

These remain exploratory rather than committed:

- Session Replay and comparative session review;
- physiological context such as heart-rate input, with explicit privacy controls;
- additional execution adapters;
- richer local session curation and recommendation;
- reusable narrative or performance profiles;
- travel mode and offline operation;
- community-contributed analysis metadata without exposing private session history.

## Roadmap maintenance rule

At the end of each development step:

1. Mark the relevant roadmap item complete or revise it.
2. Record the implemented behaviour in `CHANGELOG.md` and milestone notes.
3. Update `PROJECT_STATE.md` with the new baseline and immediate next target.
4. Add significant architecture choices to `DECISIONS.md`.
5. Add commissioning observations to `EXPERIMENT_LOG.md`.


### Step 18A5.3b — Conductor Voice Priority

Implemented; awaiting commissioning across Vector and Howl.

## Active parallel development plan — recorded at Step 18A6

### Main engineering stream

1. **Step 18A6 — HWL Library Foundation** — implemented. Local folders, indexing, fingerprints, favourites, exclusions and missing-file handling.
2. **Step 18A7 — HWL Profiler and Script Map Integration** — establish the file grammar, extract factual structure, generate a timeline and verify paused loading/playback through Howl.
3. **Step 18A8 — Curated Challenge Sessions** — bounded local selection using duration, novelty, challenge, progression, exclusions and recent history.
4. **Step 18A9 — Persona Profiles** — separate immutable conductor/safety behaviour from adjustable warmth, talkativeness, challenge style, praise and anticipation style.

### Parallel commissioning stream

Continue refining latency, silence, anticipation, reinforcement and persona instructions whenever live testing is available. Voice tuning is not the critical path for HWL engineering.

### Product sequence

Complete and consolidate Windows first, including the controlled rename to **Gwendolyn — An intelligent session conductor**. Then extract platform-neutral modules and build a touch-first Android edition centred on Gwendolyn + Howl / Coyote, local HWL playback and travel use.

- **18A7B.1 — HWL map timeline alignment:** complete; full-duration timeline aligned with the plotted envelopes.

## Step 18A8 — Curated Challenge Sessions — implemented

Transparent bounded HWL selection, rationale, preview and paused load are complete. Commission selection quality next. Step 18A9 Persona Profiles remains the next named product milestone, while challenge scoring and conductor voice continue as parallel empirical refinement streams.


### Step 18A9 — Persona Profiles — implemented
Commission preset distinction and custom controls during future live-session opportunities. Continue Windows consolidation and product rename after commissioning.


## Step 18A10 — Howl Transformation Library
Implemented non-destructive HWL interpretation recipes, fixed-duration rhythmic phrasing, transformed preview and paused load. Original files and hardware authority remain unchanged.

### Step 18A13 — Howl Scene Conductor — implemented
Named live generator scenes, timed holds, transition replay and local commissioning evidence.

### Step 18A13.1 — Unified Live Source Loading and Log Repair — complete

- One Load operation across HWL, transformed HWL, internal activities and Vector funscripts.
- Transport state preserved across source changes.
- Commissioning log path visible and persistence confirmed at disk write.

Next: commission the unified loading behaviour, then continue toward the platform-neutral transformation and multi-axis synthesis architecture before Windows product consolidation.

### Step 18A13.2 — Source-Aware Return and Verified Logging — complete

The live source layer now remembers and restores the most recently active scored source regardless of format. Transition evidence is written automatically, removing ambiguity about whether a commissioning log exists.

### Step 18A13.3 — Authoritative Clock Alignment on Source Load — implemented

Initial Howl funscript loads now join the authoritative media/session position and transport state. Commission video-linked loading and then exercise mixed sequences across funscript, generator, HWL and transformed HWL sources.

### Step 18A14 — Unified Performance Conductor — implemented
Consolidates all active source types behind one performance-state model and formal mixed-source commissioning scenarios.

### Next — Windows consolidation
Landing page and instructions; unified look and feel; one authoritative instance of each page; Session Package simplification; product rename and configuration migration; handheld/remote-desktop polish.

## Completed hotfix — Step 18A14.1
- Live UPC state reporting.
- Hard Neutral funscript resume re-synchronisation.
- Safe blocked resume when authoritative alignment is unavailable.

### Step 18A14.2 — Live UPC and Verified Stop Resume — implemented
- Live UPC state endpoint binding repaired.
- Explicit diagnostics for malformed/non-JSON API responses.
- Stop/reset → Play funscript clock re-alignment.
- FOCStim pattern catalogue access retained as a future discovery task.

### Completed: Step 18B1.1 Howl interface refinement
- Compact library viewport, merged status, 10% frequency actions, challenge/access grouping, and scene-conductor roll-up.

### Completed — Step 18B1.3

Progressive disclosure now keeps the normal Howl view focused on live operation while retaining advanced source and setup tools one click away.


## Step 18B2C
Unified product shell and Session Hub simplification completed. Howl is the reference visual language; Session Hub no longer duplicates Gwendolyn or Vector configuration.

## Step 18C1 completed
Commission the Gwendolyn–Howl capability contract in real sessions, then tune natural-language aliases, action sizing, timing and restraint.
