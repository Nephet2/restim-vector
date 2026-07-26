# Step 17A4.1 — Session Context and Privacy Foundation

## Session outcome intent
- Added Sustained, Resolved with ramp-down, Open outcome, Culminating, and User-directed choices.
- Outcome intent is passed to each new Gwendolyn Live connection as context, never as consent.
- Resolved sessions favour preserved headroom and deliberate ramp-down near closure.

## Lightweight check-ins
- Added a non-physical `report_user_state` tool with: easy, building, strong, close, too close, recovering, hold, and unknown.
- Gwendolyn is instructed to check in only at meaningful transitions or when uncertain, not on a fixed timer.
- Silence, delayed replies, and heart rate are never treated as permission to escalate.

## Privacy controls
- Local session logging can be disabled from Gwendolyn Live.
- Added Open log folder and Delete current log controls.
- Log files use random local session identifiers rather than a user name or exact timestamp.
- The technical log records interpreted state and system events, not exact spoken dialogue.
- No upload or analytics path was added.
