# Vector Throughput Audit — Step 4

## Purpose

Promote the empirically proven P0 response rate to the normal default and remove the transport-limited Immediate option after it caused ReStim instability.

## Changes

- P0 slew default changed from 20%/s to 100%/s.
- P0 response test choices are now 20, 50 and 100%/s only.
- 100%/s is labelled recommended.
- The local API rejects P0 slew requests above 100%/s as a ReStim stability guard.
- C0 remains unchanged at 20%/s pending its own audit.
- Volume and all other safeguards are unchanged.

## Evidence

Full-chain testing showed 100%/s was clearly perceptible with good fidelity, while the transport-limited Immediate mode crashed ReStim.
