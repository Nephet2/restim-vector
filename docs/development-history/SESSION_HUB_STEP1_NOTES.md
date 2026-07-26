# Session Hub Step 1 — Environment Setup and Session Package

Session Hub Step 1 adds a local, non-controlling front door for the ReStim Vector ecosystem.

## Included

- Native Windows browse controls for MPC-HC, MultiFunPlayer, ReStim and the ReStim Vector launcher.
- Configurable default Sessions and optional Logs folders.
- Machine-specific settings stored privately under `%APPDATA%\ReStimVector\settings.json`.
- Media and funscript selection.
- Local funscript validation, action count and duration extraction.
- Reusable `.session.json` packages containing only session-specific information.
- Companion profile, theme and notes fields ready for later Stagecraft integration.
- Readiness dashboard covering applications, media and funscript.
- Session Hub navigation from Vector, Darling and Gwendolyn.

## Deliberately not included

- Automatic application launching.
- Window arrangement.
- Connection management.
- Media playback control.
- Media-duration inspection.
- Stagecraft analysis or Conductor execution.
- Any hardware or motion command.

Session Hub Step 1 cannot change Vector, Darling, ReStim or connected hardware. It is configuration and validation only.

## Storage boundary

Application paths stay in the local settings file and are not copied into reusable session packages. Session packages contain media/funscript paths and session choices, but never OpenAI API keys.

## Verification

- 243 automated tests passed.
- Python compilation passed.
- Existing Step 12A Vector, Darling and Gwendolyn tests remain passing.
