# Architecture

## Design principle

**Complexity inside, simplicity outside.**

The operator uses experiential controls such as faster, gentler, more rumbly or focus higher. The mathematics and safety boundaries remain local and deterministic.

## Runtime chain

```text
MFP L0 ─────┐
            ├── Vector input selector ── Vector engine ── ReStim ── hardware
Darling T0 ─┘

Conversation ── Gwendolyn ── bounded action proposal ── Darling and/or Vector
```

MFP and Darling are mutually exclusive Vector motion sources.

## Responsibilities

### Vector

Vector owns multi-axis mapping, downstream limits, T-Code transmission, Hard Neutral, Resume and safe shutdown. Its established mapping engine should not be changed casually.

### Darling

Darling owns deterministic position generation, waveform selection, tempo, intensity, positional focus, transitions, controlled stopping and motion-linked volume equalisation. Requests beyond physical limits are weakened locally rather than emitted unsafely.

### Gwendolyn

Gwendolyn interprets conversation and proposes one or two named actions from a fixed contract. She does not emit raw T-Code. Clear actions may auto-execute; ambiguous or conflicting instructions are rejected or clarified.

### Future modules

**Stagecraft** will describe experience phases, pacing, motion intent, texture intent and cues.

**Conductor** will coordinate Stagecraft, Gwendolyn, Darling and Vector during a live experience.

Neither future module should bypass Vector Hard Neutral or Darling's physical limits.

## Safety asymmetry

- Darling controlled stop ends motion while preserving the operating context.
- Vector Hard Neutral immediately neutralises downstream output and disarms Darling live output.
- Resume releases Vector's neutral latch but does not restart or re-arm Darling.

This asymmetry is intentional.

## Bounded action contract

Examples include:

- `darling_start`, `darling_stop`
- `darling_sine`, `darling_triangle`
- `darling_full`, `darling_base`, `darling_more_base`, `darling_top`, `darling_more_top`
- `darling_slower`, `darling_much_slower`, `darling_faster`, `darling_much_faster`
- `darling_gentler`, `darling_firmer`
- Vector texture actions such as smoother or more rumbly

Step 12A permits one or two compatible ordered actions. Conflicting, duplicate, historical, stop-related or over-complex combinations are rejected before execution.
