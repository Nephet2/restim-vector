# Troubleshooting

## MFP connects but command count remains zero

Disconnect and reconnect MFP's Buttplug output. Confirm `Handy (Restim Bridge)` is selected and only L0 Position is mapped.

## Port already in use

Another ReStim Vector or Python process may still be running. Close it, or use Task Manager to end the relevant Python process. Default ports are 12345, 12346 and 8765.

## ReStim control does not visibly move

ReStim may accept external T-Code without greying or visibly animating the corresponding control. Use ReStim Vector diagnostics and test with output reduced.

## FOCStim timeout or current-limit error after range adjustment

Avoid abrupt wide range changes. Use the hold-to-trim buttons and let the slew limiter move the live value gradually. Set ranges before enabling a new axis when possible.

## Browser says Starting or loses connection

Wait for ReStim initialisation. Refresh the browser once. If the backend has exited, restart ReStim Vector.

## Logging file grows large

Logging is off at startup. Enable it only for diagnostics, then disable it when finished.


## ReStim is not running yet

Leave ReStim Vector open. It will show **ReStim disconnected — retrying** and connect automatically when ReStim becomes available.
