# Step 17A8B.1 — Unified Session Clock and Signal-Aware Interludes

- Native output, Script Map context, and Gwendolyn now consume the same native session clock.
- Small MPC-HC timing errors are phase-locked smoothly; genuine seeks snap immediately.
- Context includes clock source, age, output-awareness drift, exact last/next action timing, and intentional no-action interludes.
- Stale cues are discarded. During authored no-action interludes Gwendolyn is instructed to hold quietly and not propose filling the gap unless the user asks.
