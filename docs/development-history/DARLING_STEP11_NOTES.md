# Darling Step 11 — Gwendolyn Action Contract and Operator Housekeeping

## Purpose

Connect Gwendolyn to Darling through a narrow deterministic action contract. Gwendolyn never emits raw T-Code or changes physical limits. Darling remains responsible for motion generation, transitions, feasibility weakening, speed and acceleration limits, controlled stopping, and downstream safety compatibility.

## Bounded motion actions

- Start motion / controlled stop
- Sine / Triangle
- Full / Base / More Base / Top / More Top
- Slower / Much Slower / Faster / Much Faster
- Gentler / Firmer
- Hold position / Return to centre
- Repeat current / Back one motion step
- Capture motion baseline / Return to motion baseline

Clear local text commands execute one bounded action. Commands matching more than one action request clarification. Motion commands require Darling to be selected as Vector input. Hard Neutral blocks every motion change except the controlled stop command.

## Gwendolyn integration

- Added strict local Darling command interpreter.
- Added `/api/gwendolyn/darling-command`.
- Extended `/api/gwendolyn/action` to execute bounded Darling actions.
- Extended Gwendolyn Live and structured AI action schemas with the Darling action set.
- Existing Vector texture actions remain available and independent.

## Interface housekeeping

- Added a prominent Start and Stop panel directly below Motion state.
- Motion limits remain hard-bounded and are collapsed as an engineering inspection section.
- Motion Block is collapsed by default.
- Offline Motion Trace is collapsed by default.
- Presets remain the main operating surface.
- Controlled Stop remains distinct from Vector Hard Neutral.

## Validation

- 232 automated tests passed.
- Python compilation passed.
- Vector, Darling, Gwendolyn fallback and Gwendolyn Live JavaScript syntax checks passed.
