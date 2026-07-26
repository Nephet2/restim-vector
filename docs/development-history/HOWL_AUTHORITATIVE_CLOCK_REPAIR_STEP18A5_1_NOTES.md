# Step 18A5.1 — Authoritative Howl Clock Repair

- Repairs `/api/session-clock`: it now publishes `NativeFunscriptPlayer.position_s` (seconds), not the interpolated T0 position returned by `update()`.
- The server continues polling MPC-HC when the Howl page is the only operational tab open.
- Clock responses now identify source, age, authority and detail.
- Howl mirroring refuses unavailable or stale clocks rather than treating numeric zero as authority.
- The Howl page displays clock source and age beside Vector time, Howl time and offset.
