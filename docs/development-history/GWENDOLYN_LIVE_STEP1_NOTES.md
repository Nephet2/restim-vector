# Project Gwendolyn — Live Voice Step 1

Open:

http://127.0.0.1:8765/gwendolyn/live

The browser creates a WebRTC connection to OpenAI Realtime through Vector's
server-side SDP exchange. The standard API credential never enters the browser.

Gwendolyn can converse continuously. Casual speech does not call a tool. A
clear physical request can call `propose_vector_action` with exactly one
existing bounded Vector action.

Tool calls remain proposals:

live conversation
-> bounded function call
-> visible proposal
-> operator approval
-> deterministic `/api/gwendolyn/action`
-> function result returned to Gwendolyn

The push-to-talk page remains available at `/gwendolyn`.

Optional environment settings:

- OPENAI_REALTIME_MODEL (default: gpt-realtime-2.1)
- OPENAI_REALTIME_VOICE (default: marin)
- OPENAI_SAFETY_IDENTIFIER
