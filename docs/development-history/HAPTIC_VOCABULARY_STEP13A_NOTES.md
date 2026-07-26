# Haptic Vocabulary Lab Step 13A

This experimental milestone adds two bounded vocabulary features without changing Hard Neutral or the operator scaling contract.

## Geometric Circle

Darling now offers a Circle motion character beside Sine and Triangle. Circle uses a true alpha/beta geometric loop rather than the established A-B-C-B-A arc. Existing tempo controls set rotation rate, intensity sets radius, and position presets bias the circle centre. The governed preset handoff remains in force.

## Axis articulation curves

Volume, Carrier Frequency, Pulse Frequency, Pulse Width and Rise Time each have an optional fixed response curve:

- Flat
- Rising
- Falling
- Exponential rise
- Exponential decay

Curves are attenuation-only. Their multiplier is always between zero and one, and they act only on the dynamic component above the operator minimum. Flat is an exact pass-through of the validated Step 12A/Session Hub behaviour.

## Safety and compatibility

- Operator minimum and maximum scaling windows remain authoritative.
- Curves cannot amplify or create clipping above 1.0.
- All operator live-axis checkboxes remain enabled by default on a fresh setup.
- Hard Neutral and local Resume behaviour are unchanged.
- Session Hub Step 2 remains included.
