# Project Darling — Step 4: Vector Input Handoff

This build connects Darling to Vector's input layer while preserving MFP as the
default source.

Architecture:

MFP L0 -----+
            +--> exclusive Vector input selector --> texture engine --> ReStim
Darling T0 -+

Implemented:
- shared in-process Darling-to-Vector T0 channel;
- exclusive MFP or Darling source selection;
- MFP remains the startup default;
- selecting Darling requires it to be stopped;
- Darling selection always begins in dry-run mode;
- dry run computes Vector alpha, beta, volume, and texture state but sends
  neutral downstream;
- live output requires explicit confirmation;
- returning to MFP stops Darling and resets its mode to dry run;
- Hard Neutral stops Darling and resets Darling output to dry run;
- Resume never restarts Darling;
- Vector and Darling pages both show source, mode, T0, and preview state;
- fixed T0 contract: position 0–1, monotonic local time, increasing sample
  sequence, source identity, and running state.

Suggested first test:
1. Start Vector normally with ReStim volume at zero or hardware disconnected.
2. Open Darling and verify Vector still reports MFP.
3. Stop Darling, then select Darling as Vector input.
4. Start a slow sine and verify dry-run T0 and alpha/beta preview movement.
5. Confirm ReStim remains neutral in dry run.
6. Stop Darling, enable live output, then start the slow sine.
7. Test Hard Neutral: Darling must stop and live mode must fall back to dry run.
8. Resume Vector: Darling must remain stopped until Start block is pressed again.
9. Return the source to MFP and verify the existing MFP path resumes.
