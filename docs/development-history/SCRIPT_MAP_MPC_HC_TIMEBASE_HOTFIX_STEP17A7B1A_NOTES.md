# Step 17A7B.1a — MPC-HC Timebase Hotfix

- Corrects MPC-HC 1.7.x raw `position` and `duration` counters from milliseconds to Vector's seconds-based media clock.
- Prefers MPC-HC's formatted `positionstring` / `durationstring` values when available.
- Prevents the Script Map playhead from clamping to the end of the script and appearing stationary.
- Adds regression coverage for the exact 1.7.x millisecond format observed during commissioning.
