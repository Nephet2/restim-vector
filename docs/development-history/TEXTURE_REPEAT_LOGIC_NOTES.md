# ReStim Vector — Texture Repeat Logic

Texture scene buttons now use hybrid behaviour:

- Press the same scene repeatedly to deepen that texture.
- Press a different scene to reset internally to the captured session baseline,
  then apply the new texture once.
- Return to baseline remains an explicit operator action.
- The reset is internal and occurs before the next ordinary transmitted update.
- The proven Recovery Baseline browser interface is otherwise unchanged.
