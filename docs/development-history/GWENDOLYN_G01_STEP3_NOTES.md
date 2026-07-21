# Gwendolyn G0.1 Step 3

Fixes discovered during manual testing:

- Corrected companion state field names used by the browser panel.
- `Return to operator maximum` now reads `operator_max_percent` correctly.
- Live V0 readout now reads `live_percent` correctly.
- Companion target input bounds now follow `operator_min_percent` and `operator_max_percent`.
- API error messages are presented as readable details rather than raw JSON.
- Added regression assertions to the automated release test suite.

Automated result: 33 tests passed.
