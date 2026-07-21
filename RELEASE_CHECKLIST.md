# Step 12A Community Review Checklist

## Completed in this package

- [x] Step 12A selected as frozen known-good baseline
- [x] 239 automated tests passed at freeze point
- [x] Python and browser JavaScript syntax checks passed
- [x] README updated for Vector, Darling and Gwendolyn
- [x] architecture and safety boundaries documented
- [x] community review and known-limitations guides added
- [x] development notes moved out of the repository root
- [x] caches and compiled Python files removed
- [x] issue templates added
- [x] screenshots reviewed for obvious personal paths
- [x] source ZIP and SHA-256 generated

## Owner checks before public posting

- [ ] Extract the final ZIP into a fresh folder
- [ ] Run `install_source.bat`
- [ ] Run `run_tests.bat`
- [ ] Launch with ReStim already running
- [ ] Launch ReStim after ReStim Vector and confirm reconnection
- [ ] Verify Darling dry run, live enable and controlled stop
- [ ] Verify Hard Neutral and Resume
- [ ] Verify one single action and one two-action Gwendolyn request
- [ ] Scan the ZIP with Windows Defender
- [ ] Confirm no personal logs, paths, tokens or private scripts are present
- [ ] Upload repository and create tag `step12a-community-review`
