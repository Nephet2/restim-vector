# Project Gwendolyn — Live Voice Step 4

## Gradual volume ramps

Examples:
- reduce the volume by 10% over 30 seconds
- slowly increase it by 5 percent over one minute
- bring it down 20% over 45 seconds

Vector derives the new target from the current companion volume ceiling,
clamps it within the operator Volume range, and uses the existing deterministic
transition engine.

Bounds:
- amount: 0.5% to 100%
- duration: 0 to 300 seconds

Capability statements do not execute. For example, "you can reduce the volume
to zero" is treated as an observation unless the user clearly requests the change.

## Quiet presence

"Be quiet for a while", "stay with me but don't talk", and similar requests
enter persistent quiet-presence mode.

While quiet:
- praise, observations and incidental sounds receive no response;
- a direct "are you there?" receives a tiny answer;
- physical requests still work;
- completed changes receive a very short confirmation.

"You can talk again" returns to normal conversation.
