# Gwendolyn v0.9.0 Beta

Gwendolyn is an experimental, local-first Windows session conductor for ReStim Vector, Script Hub, MultiFunPlayer, Howl, funscripts and HWL files.

It provides one interface for choosing a source, applying bounded adjustments, preserving session clocks, moving between compatible sources and returning safely to the previous score. Gwendolyn can interpret typed or spoken requests through explicit capability contracts; local limits and Hard Neutral remain authoritative.

> **Public beta:** The commissioned paths work on the original development setup, but independent hardware and software configurations are not yet broadly validated. Begin with downstream output neutral or disconnected.

## Highlights

- Embedded Welcome and Quick Start page.
- Script Hub, MFP and Darling input routes for Vector.
- ReStim T-Code output with bounded per-axis scaling.
- Howl activities, funscript playback and indexed HWL files.
- Authoritative media-clock alignment and verified stop/resume re-synchronisation.
- Seamless source handover and source-aware Return to score.
- Gwendolyn delegated actions through explicit permissions and capability contracts.
- Local-first configuration, session state and commissioning logs.
- Latched Hard Neutral and explicit safe Resume.

## Supported commissioned routes

- Script Hub → Vector → ReStim
- MultiFunPlayer → Vector → ReStim
- Darling → Vector → ReStim
- Howl onboard activities
- Vector funscript → Howl
- Indexed HWL → Howl
- Source changes and Return to score across funscript, HWL and Howl activities
- MPC-HC authoritative session clock where configured

See [Supported configurations](docs/SUPPORTED_CONFIGURATIONS.md) for boundaries and experimental areas.

## Install from source on Windows

Requirements:

- Windows 10 or 11
- Python 3.10–3.14
- ReStim for Vector output
- Optional: MultiFunPlayer, MPC-HC and/or Howl depending on your route

Steps:

1. Download and extract the release ZIP into its own folder.
2. Run `install_source.bat`.
3. Run `run_restim_vector.bat`.
4. Follow the embedded Welcome page.
5. Test first with downstream hardware disconnected or at neutral output.

Detailed guidance:

- [Quick Start](docs/QUICK_START.md)
- [Safety](docs/SAFETY.md)
- [Gwendolyn setup](docs/GWENDOLYN_SETUP.md)
- [Troubleshooting](docs/TROUBLESHOOTING.md)
- [What you can ask Gwendolyn](docs/GWENDOLYN_ACTIVITY_GUIDE.md)

## Gwendolyn voice and AI

Vector and Howl controls can be used manually without an OpenAI account. Typed AI interpretation, transcription and live voice require a separately billed OpenAI API key. The key is supplied locally to the running process and must never be committed to the repository.

## Safety model

Gwendolyn does not bypass local limits or generate unrestricted raw output. Named actions are executed by local deterministic code. Operator ranges, ReStim calibration, downstream hardware controls and Hard Neutral remain authoritative.

Read [Safety](docs/SAFETY.md) before connected use.

## Privacy

The application is designed to run locally. Configuration, indexes, logs and session data remain on the user’s machine unless the user deliberately shares them. AI voice or transcription features may transmit relevant conversation content to the configured API provider.

See [Privacy](docs/PRIVACY.md).

## Reporting problems

Please use the supplied GitHub issue templates. Include exact reproduction steps and configuration details, but remove personal paths, API keys and intimate session information before attaching logs.

- [Community review guide](docs/COMMUNITY_REVIEW_GUIDE.md)
- [Known limitations](docs/KNOWN_LIMITATIONS.md)
- [Contributing](CONTRIBUTING.md)
- [Security](SECURITY.md)

## Release status

- Version: `v0.9.0-beta.1`
- Status: open community beta
- Automated suite: 579 tests at the Step 18C1.1 baseline before public-release sanitisation; the public candidate is revalidated before packaging.

## Licence

MIT. See [LICENSE](LICENSE).
