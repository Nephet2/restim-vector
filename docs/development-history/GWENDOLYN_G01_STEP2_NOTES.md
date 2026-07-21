# Project Gwendolyn G0.1 Step 2

Adds a manual companion test panel to the existing ReStim Vector browser interface.

Controls:
- Volume ceiling target (%)
- Transition time (0-300 seconds)
- Apply transition
- Return to operator maximum
- Companion Hard Neutral

Readouts:
- Current companion ceiling
- Companion target
- Live V0
- Transition active state

Safety:
- Operator Volume min/max remain authoritative.
- Companion requests outside the operator range are rejected.
- Hard Neutral blocks new companion volume requests.
- There is no companion Resume endpoint; only the local operator Resume control can clear Hard Neutral.

Automated test result: 33 passed.
