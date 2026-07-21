# Project Darling — Step 5: Triangle Motion and Commissioning Polish

Darling:
- adds a Triangle wave block;
- centre, requested amplitude, frequency, and phase controls;
- exact requested frequency is preserved;
- amplitude is reduced when geometric, speed, or acceleration limits require it;
- reversals are acceleration-limited and rounded rather than mathematically sharp;
- the half-cycle profile accelerates, optionally cruises at near-constant speed,
  and decelerates to zero velocity at the endpoint;
- requested and planned motion remain separately visible in the trace;
- the existing Vector handoff, dry-run, live enable, and Hard Neutral behaviour
  are unchanged.

Triangle feasibility:
- each half-cycle has duration H = 1/(2f);
- the endpoint-to-endpoint distance is 2A;
- Darling computes the largest distance that can be travelled in H while
  beginning and ending at zero velocity under the configured speed and
  acceleration limits;
- frequency is retained and amplitude is reduced when needed.

Vector:
- no signal-generation or mapping changes;
- the Manual texture scenes summary and Available without AI label are indented
  for clearer visual hierarchy.

Suggested comparison:
1. Use identical centre, amplitude, and frequency for Sine and Triangle.
2. Test in Vector dry run first.
3. Compare the alpha/beta path in ReStim.
4. Compare subjective feel at low output.
5. Record whether Triangle produces the cleaner, more funscript-like arc
   predicted from its near-constant travel speed.
