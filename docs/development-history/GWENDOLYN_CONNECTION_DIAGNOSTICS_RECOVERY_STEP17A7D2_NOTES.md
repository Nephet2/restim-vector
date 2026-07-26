# Step 17A7D.2 — Live Connection Diagnostics and Recovery

- Logs peer, ICE, signalling, data-channel, remote-audio and realtime API states.
- Shows live transport diagnostics and seconds since the last realtime event.
- Distinguishes peer loss, data-channel closure, remote audio mute/end and API errors.
- Sanitises API error text before writing local technical logs.
- In continue-on-disconnect mode, attempts one controlled reconnect after an unexpected loss.
- Automatic reconnection restores context without replaying the opening line.
- Hard Neutral fallback remains authoritative and suppresses automatic reconnect.
