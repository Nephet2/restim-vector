# Step 18A7C.1 — HWL Playback Stop and Responsive Controls

Commissioning confirmed that indexed HWL files load and play successfully through Howl.

This hotfix adds:

- a conventional **Stop** button that pauses Howl and seeks the loaded source to 0 seconds;
- no change to mute, channel power, frequency limits, or the loaded source;
- width-safe frequency inputs;
- an earlier two-column breakpoint for the manual-control area so narrow remote-desktop views do not overflow.

Pause remains pause-in-place. Stop returns to the beginning and remains stopped.
