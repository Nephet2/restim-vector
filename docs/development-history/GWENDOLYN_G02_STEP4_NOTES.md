# Project Gwendolyn G0.2 Step 4 — Live AI Proposal Adapter

This increment adds a real OpenAI Responses API adapter while preserving Vector's proposal-only safety boundary.

## Behaviour

- Reads `OPENAI_API_KEY` from the Windows user environment.
- Uses `OPENAI_MODEL` when set; otherwise defaults to `gpt-5-mini`.
- Sends only the user's instruction and bounded companion state.
- Requests strict structured output.
- Allows the model to propose `set_volume_target` or `hard_neutral` only.
- Allows a non-executable `clarify` response for ambiguous or forbidden requests.
- Passes every executable proposal through Vector's existing local validator.
- Requires a separate local button press before execution.
- Uses `store: false` in the Responses API request.
- Never exposes the API key to the browser UI, logs, source package, or proposal payload.

## First test

Enter: `Ease it back a little, and take about fifteen seconds.`

Press **Ask Gwendolyn**. Review the returned proposal, then press **Execute validated AI proposal**.

Forbidden requests such as `resume output`, `send raw T-Code`, or `expand the range` should return a clarification/refusal and leave execution disabled.
