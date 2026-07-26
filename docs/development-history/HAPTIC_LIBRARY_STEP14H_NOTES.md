# Step 14H — Haptic Library Metadata Repair

The library list and source handover were operational, but selecting another entry exposed two browser-side metadata faults.

Changes:
- replace the undefined `sceneFactory()` call with a local factory-scene identifier check;
- derive scene summary Start and Length from the actual stored `path_min_deg` and `path_max_deg` fields;
- provide safe numeric fallbacks so summaries never display `undefined`;
- preserve the working rate-matched MFP/Darling handover and visible library list.
