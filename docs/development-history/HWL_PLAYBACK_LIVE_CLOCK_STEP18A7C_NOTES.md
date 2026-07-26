# Step 18A7C — Verified HWL Playback and Live Script Map Clock

## Purpose

Connect an analysed local HWL library record to Howl's documented remote player without surrendering safety authority or inventing a second clock.

## Implemented

- Transfers the selected binary HWL to Howl through the documented `/load_hwl` endpoint.
- Encodes the original file as Base64 and preserves its filename for player identity.
- Always loads paused; playback requires a separate explicit Play action.
- Leaves Howl responsible for channel limits, output interpretation, mute and player state.
- Verifies the returned player duration against the locally analysed duration.
- Extends transfer timeout for larger local files while retaining the ordinary short control timeout.
- Adds `Load paused` beside analysed library records and inside the HWL map.
- Allows excluded-from-curation files to be loaded manually; exclusion affects future selection policy, not ownership of the user's library.
- Follows Howl's player position in the open map when title and duration match.
- Uses Howl's status response as the authoritative clock for HWL passage context.
- Makes `/api/script-context` return HWL current/upcoming passage context during Howl sessions, so Gwendolyn receives the same live timeline.

## Safety behaviour

- Loading never starts playback.
- Invalid, missing, oversized or malformed files are rejected locally.
- A duration mismatch leaves playback paused and reports the discrepancy.
- The platform firewall remains unchanged: HWL context is available only in a Howl / Coyote session.
- No HWL content is sent anywhere except the user-configured local Howl device.

## Commissioning

1. Select an analysed file and press **Load paused**.
2. Confirm Howl reports the matching filename, expected duration and paused state.
3. Check channel limits and mute state before pressing Play.
4. Open **View map** and confirm the playhead follows Howl.
5. Seek, pause and resume; confirm map and passage context follow the player.
6. Start Gwendolyn in a Howl session and confirm the log reports HWL passage context.

## Validation

- 510 automated tests passed.
- Python compilation passed.
- 7 rendered browser JavaScript blocks passed Node syntax checking.
