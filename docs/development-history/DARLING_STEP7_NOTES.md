# Project Darling — Step 7: Tempo and Motion-Linked Volume Equalisation

Tempo:
- Slower = 0.70 × the intensity preset frequency
- Current = 1.00 ×
- Faster = 1.35 ×
- Tempo is independent of waveform, position, and intensity.

Motion-linked volume equalisation:
- Vector's established volume mapping is left unchanged.
- Darling computes a motion-drive proxy from applied range and frequency.
- Full range at the selected waveform, intensity, and tempo is the 1.00×
  reference.
- Base and Top receive an inverse bounded trim because their shorter range
  naturally produces less speed-driven volume in Vector.
- Moving back to Full removes that additional trim, countering the natural
  increase caused by the longer stroke.
- Compensation is applied to the dynamic portion above Vector's configured
  minimum volume. It does not alter the minimum, maximum, manual texture
  settings, companion ceiling, or user controls.
- The trim is bounded from 0.55× to 1.85× and slews at 0.75 per second.
- The current applied multiplier and its Increasing/Reducing/Neutral effect
  are visible on Darling's page.

Character vocabulary:
- Manual engineering controls remain Sine and Triangle.
- Higher-level orchestration can later map:
  - Smoother -> Triangle plus Vector Smoother texture
  - Rumbly -> Sine plus Vector More rumbly texture
- This coordinated mapping is deliberately not enabled in Step 7; manual
  commissioning comes first.

Vector:
- PresetEngine and its signal-generation formulas are unchanged.
