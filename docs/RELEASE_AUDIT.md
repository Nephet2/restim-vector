# ReStim Vector — Release Audit

**Audited build:** Milestone 1.9A5a  
**Audit date:** 19 July 2026  
**Proposed public version:** ReStim Vector 0.1.0 RC1

## Executive verdict

**Engineering baseline: strong. Public release package: not yet ready.**

The live application has a mature safety and control model, but the current ZIP is a development archive rather than a distributable release. No evidence of personal paths or user names was found, and the active network services bind to loopback by default. The principal blockers are packaging cleanliness, licensing/provenance, stale version text, dependency pinning, public documentation, and clean-machine executable testing.

## Release blockers

### 1. Choose and include a ReStim Vector licence

The package contains no `LICENSE` file for ReStim Vector itself. A public source release must state what others may do with the code.

**Recommendation:** use the MIT licence unless there is a reason to impose stronger reciprocal terms. MIT is compatible with the principal upstream projects identified so far and suits community collaboration.

### 2. Add acknowledgements and third-party notices

The code and design were informed by:

- ReStim / diglet48
- Restim Funscript Processor / edger477
- MultiFunPlayer / Yoooi0
- Restim Companion / Si33py_S1mon and Harlekin7
- the Buttplug and T-Code ecosystems

The current package does not contain a formal acknowledgement or third-party notice file. Some comments say that a device schema was mirrored exactly from Restim Companion. Any copied or substantially derived code/schema material must be identified precisely, with its applicable licence and copyright notice.

**Required action:** create `ACKNOWLEDGEMENTS.md` and `THIRD_PARTY_NOTICES.txt`; identify which portions are original, adapted, or independently reimplemented.

### 3. Replace the development archive with a clean release tree

The audited ZIP contains approximately:

- 186 entries
- 68 Python files
- 42 batch launchers
- 49 compiled `.pyc` cache files
- 13.4 MB of CSV benchmark/reference data
- many superseded milestone implementations
- `.pytest_cache` and `__pycache__`

Only the current production modules should ship to operators. Benchmarks, historical milestones and tests belong in the source repository or a separate developer archive.

**Recommended operator package:**

```text
ReStim Vector/
├── ReStimVector.exe
├── _internal/
├── README.html
├── QUICK_START.pdf
├── LICENSE.txt
├── ACKNOWLEDGEMENTS.txt
├── THIRD_PARTY_NOTICES.txt
└── CHANGELOG.txt
```

### 4. Correct stale version and README text

The current executable code identifies itself as 1.9A5a in the console, but the web subtitle still says `Milestone 1.9A4 · operational hardening`. The README begins at 1.9A3a, tells users to run older launchers, and appends later changes in an inconsistent order.

**Required action:** establish a single version constant and use it for the browser title, subtitle, console, log metadata, package name and documentation.

### 5. Pin dependencies and establish a supported Python/build matrix

Current requirements are broad:

```text
aiohttp>=3.10
numpy>=1.24
websockets>=13
```

Unbounded minimum-only dependencies make future builds non-reproducible. The development machine used Python 3.14, while the package metadata says Python 3.10 or later.

**Required action:** select one supported build Python version, pin tested dependency versions, generate a lock file, and record the exact versions inside the executable’s About/Diagnostics information.

### 6. Add public safety and scope documentation

The application controls software used with electrical stimulation hardware. The release needs clear operational documentation, including:

- experimental software disclaimer
- use at the user’s own risk
- begin with FOCStim disconnected or output reduced
- enable new axes one at a time
- keep hardware current limiting and physical intensity control available
- Hard Neutral and Safe Exit behaviour
- what ReStim Vector does and does not control
- P2 is deliberately omitted
- no claim of medical suitability

This is not a substitute for legal advice, but publishing without an explicit safety section would be imprudent.

## Security and privacy findings

### Positive findings

- MFP input, ReStim output and browser control bind to `127.0.0.1` by default.
- No personal names, home directories, download paths or drive paths were found in the source package.
- No `eval`, `exec`, shell invocation, pickle loading or arbitrary command execution was found in the active code.
- CSV logging is opt-in and off at startup.
- Safe Exit latches neutral, repeats neutral output and closes the services.
- Friendly handling exists for occupied ports.

### Hardening recommended before RC1

- Prevent operator releases from binding the control server to non-loopback addresses, or show a prominent warning and require an advanced flag.
- Add a random per-launch control token to state-changing browser requests. Loopback-only is good, but an unauthenticated local HTTP control API is still a surface worth reducing.
- Remove the obsolete `/api/min-all` route now that the interface no longer exposes that function.
- Limit request body size and validate JSON types consistently across every endpoint.
- Include dependency vulnerability scanning in the release build process.

## Functional and safety observations

The current baseline has several strong release qualities:

- deterministic ReStim startup sequence
- hard-neutral latch and explicit resume
- repeated neutral transmission during safe exit
- latest-state transport without queue buildup
- stale-input handling
- independent output-axis ownership
- one-shot minimum/zero when disabling axes
- P0/C0 and P1/P3 slew limiting
- Volume attack/release damping
- logging off by default
- operator-visible connection/activity state
- 96 automated tests passing in the milestone build

Before RC1, add an end-to-end test that launches the packaged executable, connects mock MFP and mock ReStim endpoints, runs a short script, exercises every axis toggle, invokes Hard Neutral and confirms Safe Exit terminates the process.

## Dependency and packaging licences

The direct Python dependencies require their licence texts/notices to be included in a binary distribution:

- aiohttp — Apache License 2.0
- websockets — BSD licence
- NumPy — BSD and bundled third-party licence expressions/notices
- PyInstaller — GPLv2 with an exception permitting distribution of bundled applications

A generated `THIRD_PARTY_NOTICES.txt` should be built from the exact locked versions, not copied generically from this audit.

## Provenance questions to resolve

Before selecting the final ReStim Vector licence, classify the source into:

1. wholly original ReStim Vector implementation;
2. algorithms independently reconstructed from observed/reference outputs;
3. algorithms adapted from published upstream code;
4. literal or near-literal copied code/schema fragments.

The exact Restim Companion repository and licence still need to be confirmed. Until then, the device-schema implementation is a licensing **open item**, not a reason to panic—but it must be resolved before publication.

## Recommended repository structure

```text
restim-vector/
├── src/restim_vector/
│   ├── app.py
│   ├── engine.py
│   ├── protocol.py
│   ├── transport.py
│   ├── control_api.py
│   └── web_ui.py
├── tests/
├── docs/
│   ├── QUICK_START.md
│   ├── TECHNICAL_NOTES.md
│   ├── SAFETY.md
│   └── TROUBLESHOOTING.md
├── examples/
├── LICENSE
├── ACKNOWLEDGEMENTS.md
├── THIRD_PARTY_NOTICES.txt
├── CHANGELOG.md
├── pyproject.toml
├── requirements-lock.txt
└── README.md
```

The current 97,000-line-character single control module should be split by responsibility before long-term community maintenance. This is not an RC1 blocker if behaviour remains stable, but it should be scheduled early.

## Recommended release sequence

### RC preparation build

1. Freeze 1.9A5a signal behaviour.
2. Create a clean source tree containing only current production code.
3. Centralise version information as `0.1.0-rc1`.
4. Remove obsolete routes, old milestones, caches and benchmark outputs.
5. Add licence, acknowledgements, notices, safety documentation and changelog.
6. Pin dependencies and build a PyInstaller one-folder executable.
7. Test on a clean Windows 10/11 machine without Python installed.
8. Scan the executable with multiple antivirus engines and document likely unsigned-app warnings.
9. Publish the exact source commit used to produce the binary.

### Suggested downloads

- `ReStim-Vector-0.1.0-rc1-Windows-x64.zip`
- `ReStim-Vector-0.1.0-rc1-Source.zip`

## Audit status

| Area | Status |
|---|---|
| Core live function | Green |
| Neutral/shutdown behaviour | Green |
| Loopback network defaults | Green |
| Personal information scan | Green |
| Automated regression tests | Green |
| Public documentation | Red |
| Project licence | Red |
| Upstream provenance notices | Red |
| Clean operator package | Red |
| Reproducible dependency lock | Amber |
| Executable clean-machine test | Not yet performed |
| API local hardening | Amber |

## Bottom line

ReStim Vector is technically credible enough to prepare for community release. The remaining work is not more signal experimentation; it is disciplined software publishing. The correct next deliverable is a **clean RC1 source tree and documentation set**, followed by a Windows executable built from that exact source.
