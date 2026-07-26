# Step 18A13.3 — Authoritative Clock Alignment on Source Load

## Purpose

Align a newly loaded Howl funscript to the authoritative session clock before the handover is declared complete.

## Behaviour

- Reads the fresh MPC-HC or Script Hub internal clock before loading the selected Session Hub funscript.
- Uses the authoritative transport state when that clock is available.
- Supplies the requested position with the load request and follows with an explicit seek for compatibility.
- Records requested, applied and confirmed positions in the transition/commissioning log.
- Clamps a media position beyond the funscript duration to the funscript end and returns a visible warning.
- Falls back to ordinary transport-preserving Load when the authoritative clock is unavailable or stale.

## Commissioning target

With a video already playing at a non-zero position, loading its funscript into Howl should begin at the same media position rather than at 0:00. Mixed-source transitions and Return to score remain unchanged.

## Validation

539 automated tests passed, including authoritative alignment, transport-state adoption and out-of-range clamping.
