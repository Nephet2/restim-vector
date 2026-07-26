# Step 17A6.2 — Explicit Challenge Policy

This step introduces an explicit, trust-preserving challenge contract for Gwendolyn sessions.

- Challenge policies: Protected, Testing, Uncertain, Severe, Manual only.
- Outcome tolerance: Undesirable, Acceptable, Part of the game.
- The user explicitly authorises whether uncertainty exists; the particular session plan remains concealed during performance.
- A private per-connection plan selects challenge level, recovery generosity and whether a final crescendo is permitted.
- Session logs and JSONL replay metadata record the declared policy and outcome tolerance.
- Explicit hold, reduce, stop and Hard Neutral instructions remain authoritative in every mode.
- "Part of the game" means an unplanned culmination is not automatically scored as failure. It is not an instruction to force one.
