# ReStim Vector Step 12A — Community Review Snapshot

I am sharing a frozen community-review snapshot of **ReStim Vector**, together with its **Darling** deterministic motion generator and **Gwendolyn** bounded conversational-control layer.

The current local architecture is:

```text
Conversation → Gwendolyn → named bounded actions
                              ↓
MFP or Darling motion → Vector → ReStim → hardware
```

Gwendolyn does not emit raw T-Code. Darling and Vector remain responsible for physical limits, ramps, transitions, output bounds and stopping behaviour. Vector Hard Neutral remains local and authoritative.

## What currently works

- live MFP L0 to bounded multi-axis ReStim output;
- deterministic Sine and Triangle motion from Darling;
- continuous tempo and intensity control;
- five positional-focus landmarks and governed handoffs;
- motion-linked volume equalisation;
- conversational single- and two-action requests;
- rejection of contradictory or over-complex requests;
- dry-run-first Darling workflow and explicit live enable;
- Hard Neutral, Resume and safe shutdown.

At the freeze point, 239 automated tests passed and the integrated Gwendolyn → Darling/Vector → ReStim flow was exercised locally.

## Review requested

Constructive feedback is welcome on:

- installation and Windows compatibility;
- ReStim/MFP configurations;
- safety-state clarity;
- motion and texture behaviour;
- conversational interpretation;
- interface design and terminology;
- reproducible bugs and edge cases.

Please begin with hardware disconnected or output reduced and read `docs/SAFETY.md` first. This is experimental software, not a medical device.

Stagecraft and Conductor are planned next-layer modules but are not included in this snapshot.
