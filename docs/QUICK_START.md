# Quick Start

## 1. Prepare safely

For the first run, disconnect FOCStim or set ReStim output to zero. Keep the FOCStim hardware intensity control accessible.

## 2. Start the applications

1. Start ReStim and confirm its T-Code WebSocket service is available at `127.0.0.1:12346/tcode`.
2. Start ReStim Vector with `run_restim_vector.bat`.
3. Start MFP and connect its Buttplug output to `127.0.0.1:12345`.
4. Select the synthetic device `Handy (Restim Bridge)`.
5. Map only MFP L0 Position to the synthetic stroker axis.

## 3. Confirm the chain

The operator panel should show MFP and ReStim connected. Start script playback. The Live indicator should pulse and the command count should rise.

## 4. Enable outputs deliberately

Volume is enabled by default. Enable C0, P0, P1 and P3 one at a time. ReStim may not visibly grey or animate externally driven controls; verify carefully with output reduced.

## 5. Set intensity

A typical workflow is:

`Vector V0 × ReStim Volume × FOCStim hardware potentiometer`

Start low. Raise ReStim Volume only after playback begins, then use the FOCStim hardware control for final intensity.

## 6. Stop safely

Use `Hold to exit safely` in the browser, or press `Q` in the console. ReStim Vector latches Hard Neutral, repeats the neutral command, closes connections and exits.


## Startup order

ReStim Vector, ReStim, and MFP may be started in any order. ReStim Vector remains open and retries ReStim automatically every five seconds.
