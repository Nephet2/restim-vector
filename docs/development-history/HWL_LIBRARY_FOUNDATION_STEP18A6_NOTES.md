# Step 18A6 — HWL Library Foundation

## Purpose

Make user-owned `.hwl` files first-class local assets without copying them or sending their contents to a cloud service.

## Implemented

- One or more user-selected HWL folders may be indexed recursively.
- Files remain in place; Gwendolyn stores only local paths, size, modified time, SHA-256 fingerprint and curation flags.
- The index detects missing files after rescans.
- Search is available by title or relative path.
- Users may mark files as favourites or exclude them from future curation.
- The Howl page displays roots, counts, file status and analysis readiness.
- The index uses a schema-versioned local JSON record.
- Structural parsing and direct indexed-file playback are deliberately deferred to Step 18A7 because the HWL format and Howl transfer/loading contract must first be established and tested.

## Privacy

No HWL file content is uploaded. The library index is local-first and records only the minimum metadata required for discovery and future analysis.

## Next

Step 18A7 will establish the HWL parser, factual profile, Script Map timeline and a verified paused-load/playback path into Howl.
