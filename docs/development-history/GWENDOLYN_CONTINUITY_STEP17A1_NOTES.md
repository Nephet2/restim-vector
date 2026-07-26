# Step 17A1 — Gwendolyn Continuity Foundation

This milestone adds controlled, inspectable continuity between voice sessions.

## Included

- A private relationship profile stored under the current Windows user profile.
- Approved and proposed acting notes, kept separate until the operator approves them.
- Up to twelve factual session summaries, with the three most recent supplied to Gwendolyn.
- A compact continuity passport assembled when a realtime voice session connects.
- Session Hub controls to edit preferences, review acting notes and add a factual summary.
- Continuity is deliberately excluded from reusable `.session.json` packages.
- Raw voice transcripts are not retained by this feature.

## Boundaries

The first version does not infer preferences autonomously, summarize transcripts, or alter the live signal. It carries only user-editable profile data, approved notes, factual summaries and the current session definition into the next voice connection.
