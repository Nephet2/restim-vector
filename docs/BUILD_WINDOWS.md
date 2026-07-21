# Building the Windows executable

This source release includes a PyInstaller one-folder recipe.

## Build

1. Use 64-bit Windows 10 or 11 with Python 3.10–3.14.
2. Extract the source ZIP fully; do not run the scripts from inside the ZIP preview.
3. Run `install_source.bat`.
4. Run `build_windows.bat`.
5. The output appears in `dist\ReStimVector\`.

Copy the **entire** `ReStimVector` folder for testing. `ReStimVector.exe` depends on the adjacent `_internal` folder.

The build script also copies the README, Quick Start, Safety guide, troubleshooting, licence, acknowledgements, changelog and third-party notices into the output folder.

## Clean-machine test

1. Start Windows Sandbox.
2. Copy `dist\ReStimVector\` to the Sandbox desktop.
3. Open the copied folder and run `ReStimVector.exe`.
4. Confirm the control panel opens without Python being installed in Sandbox.

ReStim and MFP do not need to be installed for this first launch-independence test.

## Required validation before publication

- Test on clean Windows 10 and Windows 11 systems with no Python installed.
- Confirm MFP input, ReStim output, browser control, all axis toggles, Hard Neutral and Safe Exit.
- Confirm no personal paths are embedded.
- Scan the ZIP and executable with reputable malware scanners.
- Publish the exact source tree used to create the binary.
- Bundle licences and notices with the binary.

A one-folder build is preferred for RC1 because it starts faster and is easier to inspect than a compressed single-file executable.


## Packaged startup defaults

The PyInstaller executable detects that it is running as a packaged application. Double-clicking `ReStimVector.exe` therefore enables live mode and opens the browser control panel automatically. Source runs remain non-live by default. Developers may override packaged defaults with `--no-live` and/or `--no-open-browser`.
