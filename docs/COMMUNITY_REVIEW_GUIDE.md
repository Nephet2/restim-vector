# Community Review Guide

Thank you for reviewing ReStim Vector. The most valuable feedback is specific, reproducible and explicit about the test conditions.

## Review priorities

1. Clean installation on Windows 10 or 11.
2. ReStim and MFP connection/reconnection behaviour.
3. Dry-run and live-state clarity.
4. Hard Neutral, Resume and safe-exit behaviour.
5. Darling waveform, tempo, intensity and position transitions.
6. Gwendolyn interpretation of clear, ambiguous and two-part requests.
7. Interface hierarchy, terminology and accessibility.
8. Hardware or configuration differences not represented by the original test system.

## Safe testing sequence

1. Read `docs/SAFETY.md`.
2. Begin with downstream hardware disconnected or output at zero.
3. Verify the browser interface and connection indicators.
4. Test Vector with dry-run or reduced output.
5. Select Darling and test dry-run before enabling live output.
6. Enable axes and features one at a time.
7. Confirm Hard Neutral before extended testing.

## Good bug report

Include:

- Windows version;
- Python version or packaged-build details;
- ReStim version and relevant configuration;
- MFP version, if applicable;
- exact steps to reproduce;
- expected result;
- actual result;
- whether the action physically executed despite a UI error;
- console output or opt-in logs with personal paths removed;
- screenshot where useful;
- whether the problem reproduces with hardware disconnected.

Do not upload personal scripts, identifying logs or copyrighted media.

## Useful design feedback

Please distinguish between:

- a safety or functional defect;
- a compatibility issue;
- terminology that does not match perceived behaviour;
- a visual or workflow improvement;
- a proposed new capability.

That separation helps prevent cosmetic requests from accidentally disturbing stable motion and safety code.
