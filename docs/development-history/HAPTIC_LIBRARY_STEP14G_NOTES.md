# Step 14G — Haptic Library Initialisation Repair

The visible library control was not the underlying fault. Its population routine existed but was never called during control-panel startup. The empty selection then made Start submit an empty pattern identifier.

Changes:
- call `refreshHapticLibrary()` immediately during startup;
- refresh library state every two seconds;
- preserve a valid operator selection during refresh;
- block Start when no valid scene or pattern is selected;
- retain the Step 14F right indent and flat list rendering.
