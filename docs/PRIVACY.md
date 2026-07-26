# Privacy

Gwendolyn is designed as a local-first application.

## Stored locally

Depending on the features used, the application may store:

- local software and folder paths;
- Howl connection details and permissions;
- HWL file indexes and factual profiles;
- session configuration and continuity preferences;
- commissioning and diagnostic logs;
- selected source and transport state.

These files are normally kept under the current Windows user profile, including `%APPDATA%\ReStimVector`.

## Network activity

Local integrations use localhost or the local network. Features that use an external AI API may transmit the text or audio necessary to provide transcription, interpretation or voice responses. Review the configured provider’s terms before enabling those features.

## What is not uploaded automatically

Gwendolyn does not intentionally upload HWL or funscript file contents, local indexes, session logs or media files. Sharing a diagnostic file or GitHub issue is a deliberate user action.

## Before sharing logs

Review files and remove:

- names and personal details;
- local paths that reveal identity;
- access keys or API keys;
- intimate session descriptions;
- media titles you do not wish to disclose.

## Deletion and export

User data can be backed up or deleted by copying or removing the application data directory while Gwendolyn is closed. Future releases may provide a dedicated in-app export and deletion interface.
