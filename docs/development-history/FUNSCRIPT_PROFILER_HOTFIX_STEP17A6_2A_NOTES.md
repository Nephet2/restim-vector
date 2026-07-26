# Step 17A6.2a — Funscript Profiler Endpoint Hotfix

- Imports the local funscript analyser into the Vector web application.
- Repairs the `/api/funscript-profile` endpoint, which previously raised a `NameError` after a file was selected.
- Adds a regression test using a valid three-action funscript payload.
