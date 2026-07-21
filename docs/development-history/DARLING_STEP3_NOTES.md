# Project Darling — Step 3: Fixed Domain and Graceful Reshaping

Darling remains offline-only.

Changes:
- the T0 position domain is fixed at 0.0–1.0;
- editable minimum and maximum position fields are removed;
- Motion state and Motion block are independently collapsible;
- Motion limits remain visible;
- sine frequency is preserved when a request exceeds speed, acceleration, or geometric limits;
- amplitude is automatically reduced to the largest feasible value;
- requested and applied amplitudes are shown separately;
- the limiting factor is identified;
- the graph shows requested motion in grey and feasible planned T0 in blue.

For sine frequency f and angular frequency ω = 2πf:

applied amplitude = min(
    requested amplitude,
    centre,
    1 - centre,
    max speed / ω,
    max acceleration / ω²
)

This is a deliberate asymmetric policy: Darling may reduce downstream effect, but
does not silently create a stronger or harsher result.
