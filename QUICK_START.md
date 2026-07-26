
## Configure MultiFunPlayer to send LO to Vector

In MultiFunPlayer, set the output endpoint to `127.0.0.1` port `12345`. Add a device mapping from the `L0`/`LO` source axis to the ReStim/Handy bridge device using the `Position` actuator and `PolledUpdate`. Start Vector before playback and confirm its LO input indicator becomes active. ReStim remains connected separately to Vector at `ws://localhost:12346`.

If MFP moves but Vector receives no LO, recheck port `12345` and the device map. If input is duplicated or erratic, close any duplicate MFP or media-player instance. Manual funscript loading remains a valid fallback when MFP repository matching is unavailable.

## Native funscript playback (Step 17A8A)

1. Select the video and matching `.funscript` in Session Hub.
2. Start MPC-HC and confirm its web interface remains available at `http://127.0.0.1:13579`.
3. Open Vector and select **Native funscript** under Input source.
4. Confirm the readout says **Clock locked** before raising any downstream hardware level.
5. Commission first with ReStim/FOCStim output at zero. Pause, resume and seek the video; Native position should follow without MFP running.

MFP remains selectable as the comparison and fallback source. Hard Neutral remains authoritative.
