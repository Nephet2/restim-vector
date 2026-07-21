# ReStim Vector — Community Review Snapshot (Step 12A)

ReStim Vector is an experimental, local-first control system that turns a single linear motion source into bounded multi-axis T-Code for ReStim. The current snapshot also includes:

- **Darling** — deterministic real-time motion generation;
- **Gwendolyn** — conversational interpretation through a narrow bounded action contract;
- **Vector** — multi-axis transformation, output limits and downstream safety authority.

This repository is a frozen community-review snapshot of the known-good **Step 12A** integration. It is not a medical device and is not presented as production-ready software.

![Gwendolyn Live coordinating bounded actions](docs/images/gwendolyn-live-step12a.png)

## Why share it now?

The core architecture is working end to end:

```text
Conversation
    ↓
Gwendolyn — interprets intent and proposes named bounded actions
    ↓
Darling — generates deterministic, physically limited motion
    ↓
Vector — maps motion into bounded ReStim texture and output
    ↓
ReStim / FOCStim
```

Community review is particularly welcome on installation, hardware compatibility, interface clarity, terminology, safety behaviour and reproducible edge cases.

## Current capabilities

### Vector

- accepts MFP L0 or Darling T0 as exclusive input sources;
- generates L0, L1, V0, C0, P0, P1 and P3;
- provides per-axis enable and bounded scaling controls;
- includes latched Hard Neutral, explicit Resume and safe shutdown;
- binds its browser and WebSocket services to localhost by default.

### Darling

- Hold, Sweep, Sine and acceleration-limited Triangle motion;
- continuous tempo and intensity targets with smooth ramps;
- Full, Base, More Base, Top and More Top positional focus;
- governed position handoffs that preserve tempo and intensity;
- motion-linked volume equalisation;
- controlled stop distinct from Vector Hard Neutral.

### Gwendolyn

- conversational control through named local actions rather than raw T-Code;
- automatic execution of clear proposals when enabled;
- one- or two-action ordered requests;
- rejection of conflicting, duplicate or over-complex requests;
- independent local enforcement by Darling and Vector.

## Safety model

The AI layer does not generate raw motion or bypass local limits. Darling and Vector execute only recognised actions and remain responsible for ramps, feasibility, output bounds and stopping behaviour. Vector Hard Neutral is local, deterministic and authoritative.

Read [Safety](docs/SAFETY.md) before connected use. Begin with stimulation hardware disconnected or output reduced, and keep the physical intensity control accessible.

## Install from source on Windows

Requirements:

- Windows 10 or 11;
- Python 3.10–3.14;
- ReStim;
- MultiFunPlayer for MFP input, where used.

Steps:

1. Extract the ZIP into its own folder.
2. Run `install_source.bat`.
3. Start ReStim.
4. Run `run_restim_vector.bat`.
5. Open `http://127.0.0.1:8765` if the browser does not open automatically.
6. Test first with downstream output neutral or disconnected.

See [Quick Start](docs/QUICK_START.md) and [Troubleshooting](docs/TROUBLESHOOTING.md).

### Enabling Gwendolyn voice

Vector and Darling can be used without an OpenAI account. Gwendolyn typed AI, push-to-talk transcription and live voice require a separately billed OpenAI API key.

Read **[Gwendolyn Voice and OpenAI API Setup](docs/GWENDOLYN_SETUP.md)** before attempting to connect live voice. Never commit an API key to this repository.

## Network defaults

- MFP/Buttplug input: `ws://127.0.0.1:12345`
- ReStim T-Code output: `ws://127.0.0.1:12346/tcode`
- Operator interface: `http://127.0.0.1:8765`

## Verification status

At the Step 12A freeze:

- 239 automated tests passed;
- Python compilation passed;
- Vector, Darling, Gwendolyn fallback and Gwendolyn Live JavaScript syntax checks passed;
- the integrated flow was tested locally with Gwendolyn, Darling, Vector, ReStim and FOCStim.

This does not imply broad hardware compatibility. Independent testing is one purpose of this review snapshot.

## Giving useful feedback

Please read [Community Review Guide](docs/COMMUNITY_REVIEW_GUIDE.md). Reproducible reports are far more useful than “it broke,” charming though that ancient diagnostic may be.

## Project status

- **Frozen baseline:** Step 12A
- **Review focus:** stability, usability, safety boundaries and compatibility
- **Not yet included:** Stagecraft and Conductor
- **Planned direction:** Stagecraft authors experience structure; Conductor coordinates live execution without weakening the existing local action contracts.

## Documentation

- [Architecture](docs/ARCHITECTURE.md)
- [Quick Start](docs/QUICK_START.md)
- [Safety](docs/SAFETY.md)
- [Community Review Guide](docs/COMMUNITY_REVIEW_GUIDE.md)
- [Known Limitations](docs/KNOWN_LIMITATIONS.md)
- [Troubleshooting](docs/TROUBLESHOOTING.md)
- [Gwendolyn Voice and OpenAI API Setup](docs/GWENDOLYN_SETUP.md)
- [GitHub Upload Guide](docs/GITHUB_UPLOAD_GUIDE.md)
- [Contributing](CONTRIBUTING.md)
- [Acknowledgements](ACKNOWLEDGEMENTS.md)
- [Third-party notices](THIRD_PARTY_NOTICES.txt)

## Licence

MIT. See `LICENSE`.
