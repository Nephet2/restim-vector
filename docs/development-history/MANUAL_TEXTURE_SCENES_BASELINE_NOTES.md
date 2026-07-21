# ReStim Vector — Manual Texture Scenes Baseline

The deterministic texture scenes now live directly in the Output ranges panel
and are available independently of AI mode.

## Manual controls

- More rumbly
- Smoother
- Sharper
- Lighter
- Heavier
- More pronounced
- Capture session baseline
- Hold this texture
- Return to baseline

The manual buttons and Gwendolyn use the same deterministic scene mappings.
There is one texture vocabulary and one implementation, avoiding duplicate
behaviour or hidden AI-only variants.

Lighter lowers the Volume floor only. More pronounced raises the Volume floor
only. All other scenes preserve the Volume range while changing the texture
axes. Return to baseline restores the captured C0, P0, P1, P3 and Volume
ranges.
