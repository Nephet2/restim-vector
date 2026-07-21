# Safety

ReStim Vector is experimental software for use with third-party electrostimulation software and hardware. It is not a medical device and makes no claim of medical suitability. Use is at your own risk.

## Required precautions

- Understand and follow the safety guidance for ReStim and your stimulation hardware.
- Begin every unfamiliar configuration with FOCStim disconnected or output reduced.
- Enable additional generated axes one at a time.
- Keep hardware current limiting and the physical intensity control available.
- Do not rely on software as the only means of stopping output.
- Stop immediately if output is unexpected, painful, unstable or causes hardware errors.
- Do not expose the control server to other computers or untrusted software.

## Software safeguards

ReStim Vector includes:

- deterministic neutral-first startup;
- a latched Hard Neutral and explicit Resume;
- stale-input neutral handling;
- repeated neutral transmission during safe exit;
- latest-state transport without queues;
- slew limiting for C0/P0 and P1/P3;
- damped Volume response;
- logging off by default.

These safeguards reduce risk but do not replace correct ReStim configuration, hardware safeguards or user judgement.
