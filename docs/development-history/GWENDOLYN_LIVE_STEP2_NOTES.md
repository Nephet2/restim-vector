# Project Gwendolyn — Live Voice Step 2

This build keeps Vector and Gwendolyn as separate pages for fault isolation,
while integrating their navigation and status.

Vector changes:
- Open Gwendolyn Live button in the header.
- AI indicator beside MFP, ReStim and Live.
- The AI indicator blinks while a live Realtime tab is connected.
- Manual texture scenes are independently collapsible and start rolled up.

Live page changes:
- Auto-execute clear proposals toggle, off by default.
- With it off, every tool proposal still requires approval.
- With it on, a valid bounded tool call executes through the existing
  deterministic action endpoint.
- Ambiguous language still causes spoken clarification, not a tool call.
- Hard Neutral and endpoint validation remain authoritative.
- Gwendolyn's responses are shorter, quieter and less repetitive.

The live page posts a short local heartbeat. Vector expires the AI indicator
automatically if the live tab disappears without a clean disconnect.
