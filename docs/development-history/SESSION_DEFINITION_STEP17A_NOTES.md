# Step 17A — Session Definition Foundation

Step 17A introduces schema version 2 for portable ReStim Vector session definitions.

The definition can describe:
- identity, description, theme and objective;
- Gwendolyn profile and opening/closing lines;
- preferred and fallback sources;
- initial movement, texture, direction and bounded volume range;
- permitted action families and auto-execution preference;
- ordered narrative phases expressed as intentions;
- observational heart-rate preference.

The file does not contain API keys, machine application paths, hardware calibration, electrode information or an instruction to exceed local limits. Hard Neutral, Vector ranges, ReStim calibration and physical hardware controls remain authoritative.

Version 1 Session Hub packages remain loadable and are upgraded in memory with conservative defaults.
