# Gwendolyn G0.2 Step 1 — Deterministic Text Director

Adds a deliberately small text interpretation layer above the proven G0.1 API.

Supported examples:

- `make it gentler`
- `make it stronger`
- `build slowly`
- `set volume to 60% over 10 seconds`
- `hold`
- `return to maximum`
- `hard neutral`

Safety behaviour:

- Interpretation only previews a structured action.
- Nothing executes until **Execute approved action** is pressed.
- Existing companion API validation and Vector safety limits remain authoritative.
- Unsupported language is rejected rather than guessed.
- There is still no AI model and no raw T-Code path.
