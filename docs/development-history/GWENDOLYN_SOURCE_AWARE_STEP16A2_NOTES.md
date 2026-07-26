# Step 16A2 — Source-Aware Gwendolyn and Live Geometry

This milestone separates source-generator commands from source-independent orchestration.

## Source-independent overlays

Gwendolyn may apply Full Sweep, Top Focus, Base Focus, Near Circle, Circle, and texture actions while either MFP or Darling supplies T0.

## Source-specific controls

Darling waveform, tempo, start/stop, and direct source-position commands still require Darling to be selected.

## Authoritative display

Every applied Haptic scene increments a geometry revision. The Vector page treats a new revision as authoritative and redraws the alpha/beta path even if an older browser edit state was latched.
