# Haptic Vocabulary Lab Step 13F

Focused motion calibration and internal-generator timing repair.

- Darling compact controls now display and apply an authoritative frequency in Hz (0.05–10.00 Hz).
- Starting or restarting Sine/Triangle synchronises the engine tempo state with the requested frequency, preventing the continuous controller from silently restoring 1 Hz.
- Slower/Faster update a running generator immediately.
- Alpha/Beta UI and output now share the same convention: A at top, B lower-left, C lower-right; increasing degrees run anticlockwise.
- Added the missing pointer-angle conversion and enlarged effective drag interaction to the full motion plot, repairing both arc handles.
- Reverse remains available only for continuous circular motion.
- Existing articulation curves, Session Hub, safety interlocks, Hard Neutral, and downstream bounds are unchanged.
