# Project Darling — Step 1: Hold and Sweep

Darling is introduced as a separate local module at:

`http://127.0.0.1:8765/darling`

This is an offline planner build. It does not feed MFP, Vector, ReStim, or
physical output.

Implemented:
- separate Darling page and shared Vector/Gwendolyn/Darling navigation;
- live position, speed, and acceleration readouts;
- configurable position limits;
- configurable maximum speed and acceleration;
- deterministic Hold block;
- deterministic Sweep block;
- smooth stop;
- return to centre;
- immediate Darling-motion stop;
- requested-versus-planned T0 trace;
- server-side bounded motion planner with fixed integration substeps.

Responsibility boundary:
- Darling plans bounded T0 motion.
- Vector remains the downstream texture, delivery, and safety authority.
- Darling Stop is not Vector Hard Neutral.
- There is no input-source switch or physical handoff in Step 1.

Suggested first test:
1. Open Darling from Vector.
2. Leave the default limits.
3. Start Sweep and watch position, velocity, acceleration, and graph.
4. Use Smooth stop.
5. Start Hold at 0.70.
6. Return to centre.
7. Try invalid endpoints to confirm rejection.
