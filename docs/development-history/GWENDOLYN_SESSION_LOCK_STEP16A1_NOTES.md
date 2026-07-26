# Step 16A1 — Single Gwendolyn Session Lock

This release makes realtime voice ownership exclusive per running Vector instance.

- The first connected browser tab owns microphone and remote-audio control.
- Additional Gwendolyn Live tabs open in observer mode.
- Observer tabs retain read-only Vector and heart-rate telemetry.
- Explicit takeover displaces the previous lease before a new voice connection is made.
- The server independently rejects realtime session creation by a non-owner tab.
- Closing or disconnecting the owner releases the lease; abandoned leases expire automatically.
- Auto-execute clear proposals remains off by default during commissioning.

The signal engine and bounded-action behaviour are unchanged.
