# Gwendolyn Architecture and Product Decisions

Last updated: 25 July 2026

This file records decisions that should survive individual chats and milestone notes. Entries may be superseded, but should not be silently deleted.

## D-001 — Gwendolyn is the product; Vector is an adapter

Status: Accepted

Decision:

- Use **Gwendolyn — An intelligent session conductor** as the top-level product identity.
- Retain **Vector** for the ReStim / FOCStim execution adapter.
- Retain **Howl** for the Coyote execution adapter.

Reason:

The architecture has grown beyond ReStim and Vector. Session Hub, Gwendolyn Live and Script Map now sit above multiple execution engines.

Consequence:

A controlled rename and configuration migration are required after current commissioning work.

## D-002 — Platform selection is authoritative

Status: Implemented in Step 18A5.2

Decision:

Session Hub selects one active physical platform. Capability enforcement must occur in software and at the engine boundary, not only in conversational instructions.

Reason:

Conversational context is not a sufficient safety or integrity boundary.

## D-003 — Clear in-bounds requests execute automatically

Status: Accepted design principle

Decision:

Clear requests inside approved limits should execute without separate confirmation. Clarification is reserved for genuine ambiguity. Hard limits and platform permissions remain authoritative.

## D-004 — Privacy-first and local-first

Status: Accepted design principle

Decision:

Session files, configuration, analysis, continuity and history should remain local unless the user explicitly chooses otherwise. Collection should be minimal and deletion/export should be understandable.

## D-005 — Windows first, Android after architecture stabilises

Status: Accepted roadmap direction

Decision:

Complete and consolidate Windows before beginning the Android implementation. Separate platform-neutral orchestration and analysis layers before porting.

Reason:

Porting a moving architecture would duplicate defects and create two inconsistent products.

## D-006 — Android begins with Howl / Coyote

Status: Accepted roadmap direction

Decision:

The first Android edition should focus on portable Gwendolyn + Howl / Coyote use, including local HWL sessions and voice. It should not attempt to reproduce every Windows subsystem immediately.

## D-007 — Voice comments should be earned by context

Status: Accepted for Step 18A5.3

Decision:

Prefer anticipation, challenge framing and positive reinforcement grounded in Script Map. Suppress repeated availability language unless the user expresses uncertainty, discomfort or asks for support.

## D-008 — Low-confidence speech must not trigger actions

Status: Accepted for Step 18A5.3

Decision:

Empty, fragmentary or low-confidence transcripts should not execute physical actions. The interface should show microphone/input state clearly.

## D-009 — HWL files are potential scores, not merely playback assets

Status: Roadmap decision

Decision:

Develop local HWL indexing and profiling so Script Map and Gwendolyn can understand passage structure, support narration and enable bounded curated-choice sessions.

## HWL library authority — Step 18A6

HWL files remain in user-selected folders. Gwendolyn indexes them in place rather than copying a potentially large collection. The local index stores fingerprints and user curation flags. Structural analysis is factual first; subjective challenge labels are derived later and remain revisable. Voice/persona refinement proceeds in parallel rather than blocking HWL development.

## 2026-07-25 — Howl owns the live HWL clock

For HWL sessions, the local profiler owns factual analysis, but Howl's returned player status owns playback position and state. Gwendolyn and the visible HWL map consume that same clock. Files are always transferred paused through the documented `load_hwl` endpoint; loading and playing remain separate actions.

The library's Exclude flag means exclude from future curation, not prohibit manual playback.

## Curated sessions remain reviewable

Curated HWL selection is advisory and transparent. Gwendolyn may rank and explain eligible files, but the chosen file is loaded paused; playback and physical-output changes remain separate deliberate actions. Excluded, missing and unanalysed files are ineligible.

## Persona is presentation, not authority
Gwendolyn persona profiles may alter warmth, speech density, directiveness, playfulness, praise and anticipation. They must never alter safety policy, platform selection, capability permissions, local limits, tool semantics or the authority of stop, hold, reduce and Hard Neutral requests.


## Step 18A10 — Howl Transformation Library
Implemented non-destructive HWL interpretation recipes, fixed-duration rhythmic phrasing, transformed preview and paused load. Original files and hardware authority remain unchanged.

## 2026-07-26 — Howl Load preserves transport state

All Howl source types use one user-facing **Load** action. Loading a new source preserves whether Howl is currently playing or paused/stopped and never alters mute, power or frequency limits. Source type is an implementation detail beneath a consistent conductor interface.
