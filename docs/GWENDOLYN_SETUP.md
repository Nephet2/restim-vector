# Gwendolyn Voice and OpenAI API Setup

This guide explains how to enable **Gwendolyn Live voice** and the **push-to-talk fallback** in ReStim Vector Step 12A.

Vector and Darling do not require an OpenAI account. An OpenAI API key is required only for Gwendolyn's AI interpretation, transcription and live voice features.

## What requires an API key?

| Feature | OpenAI API required? |
|---|---:|
| Vector with MFP input | No |
| Darling manual motion controls | No |
| Manual Vector texture scenes | No |
| Gwendolyn typed AI interpretation | Yes |
| Gwendolyn push-to-talk transcription | Yes |
| Gwendolyn Live realtime voice | Yes |

## Important: ChatGPT Plus is separate

A ChatGPT Free, Plus, Pro, Business or Enterprise subscription does **not** automatically provide API credits.

The OpenAI API has separate billing and usage controls:

- OpenAI API platform: <https://platform.openai.com/>
- API billing overview: <https://platform.openai.com/settings/organization/billing/overview>
- OpenAI explanation of separate ChatGPT and API billing: <https://help.openai.com/en/articles/9039756-managing-billing-settings-on-chatgpt-web-and-platform>

API use may incur charges. Review your API usage and limits before enabling Gwendolyn Live.

## 1. Create an OpenAI API key

1. Sign in at <https://platform.openai.com/>.
2. Open the API keys page: <https://platform.openai.com/api-keys>.
3. Create a new secret key.
4. Copy the key immediately and store it securely.

Treat the key like a password:

- never post it in Discord, screenshots or issue reports;
- never place it in this repository;
- never commit it to GitHub;
- revoke it from the API keys page if it is exposed.

## 2. Add the API key to Windows

ReStim Vector reads the key from the Windows user environment variable:

`OPENAI_API_KEY`

### Recommended permanent setup

1. Open **Windows PowerShell**.
2. Run the following command, replacing the placeholder with your real API key:

```powershell
[Environment]::SetEnvironmentVariable(
    "OPENAI_API_KEY",
    "PASTE_YOUR_API_KEY_HERE",
    "User"
)
```

3. Close PowerShell.
4. Close any running ReStim Vector console window.
5. Start ReStim Vector again using `run_restim_vector.bat`.

The application must be restarted because an already-running process cannot see a newly added environment variable.

### Temporary setup for one PowerShell session

This is useful for testing without saving the key permanently:

```powershell
$env:OPENAI_API_KEY="PASTE_YOUR_API_KEY_HERE"
.\run_restim_vector.bat
```

The temporary value disappears when that PowerShell window is closed.

## 3. Optional model settings

Step 12A has built-in defaults. Most users should leave these unchanged initially.

Optional Windows user environment variables:

| Variable | Step 12A default | Purpose |
|---|---|---|
| `OPENAI_MODEL` | `gpt-5-mini` | Typed and push-to-talk interpretation |
| `OPENAI_TRANSCRIBE_MODEL` | `gpt-4o-mini-transcribe` | Push-to-talk transcription |
| `OPENAI_REALTIME_MODEL` | `gpt-realtime-2.1` | Gwendolyn Live realtime voice |
| `OPENAI_REALTIME_VOICE` | `marin` | Realtime voice |
| `OPENAI_SAFETY_IDENTIFIER` | unset | Optional stable safety identifier |

Model availability can change. Leave the defaults alone unless the application reports that a model is unavailable.

An optional setting can be added with the same Windows method:

```powershell
[Environment]::SetEnvironmentVariable(
    "OPENAI_REALTIME_VOICE",
    "marin",
    "User"
)
```

Restart ReStim Vector after changing any environment variable.

## 4. Start ReStim Vector

1. Start ReStim.
2. Run `run_restim_vector.bat`.
3. Open <http://127.0.0.1:8765>.
4. Open the **Gwendolyn** module.
5. Confirm that Vector reports its normal local connections.
6. Test with Darling selected in **dry-run** mode before enabling live output.

## 5. Enable microphone permission

Gwendolyn runs in your browser on localhost.

When the browser requests microphone access:

1. Choose **Allow**.
2. Confirm that the address is `127.0.0.1:8765`.
3. If permission was previously denied, click the site controls icon beside the address bar and change Microphone to **Allow**.
4. Refresh the page after changing permission.

Audio is handled for the requested live or transcription operation. Do not assume that other software on the computer follows the same privacy behaviour.

## 6. Connect Gwendolyn Live

On the Gwendolyn Live page:

1. Keep **Auto-execute clear proposals** off for the first test if you prefer manual approval.
2. Click **Connect live voice**.
3. Wait for the status to show **Live voice connected**.
4. Speak naturally.
5. Watch the **Pending bounded proposal** and **Live event log**.

A physical change must still become a recognised bounded action. Gwendolyn does not send raw T-Code.

### Safe first test

Use Darling in dry-run mode and say:

> Change to triangle.

Expected result:

- Gwendolyn interprets the phrase;
- a bounded Darling action is proposed;
- the action is approved or auto-executed according to the checkbox;
- Darling changes motion character;
- downstream output remains neutral while dry-run is active.

Then try:

> Make it a little faster and more rumbly.

Step 12A may execute up to two compatible bounded actions in spoken order.

## 7. Push-to-talk fallback

If live voice is unavailable:

1. Click **Open push-to-talk fallback**.
2. Hold **Hold to speak**.
3. Speak one clear request.
4. Release the button.
5. Review the transcript.
6. Click **Ask Gwendolyn**.
7. Review and execute the resulting bounded proposal.

Push-to-talk is not the same as continuous live voice. It records a short utterance, transcribes it, and places the text into the editable instruction box.

## 8. Auto-execution

When **Auto-execute clear proposals** is enabled:

- clear, valid bounded proposals execute automatically;
- ambiguous, conflicting or unsupported requests do not execute;
- Hard Neutral remains local and authoritative;
- Darling and Vector still apply their own limits and transition rules.

For first commissioning, use:

- hardware disconnected or intensity reduced;
- Darling dry-run;
- auto-execution disabled until the interpretation is understood.

## 9. Connection indicators

A healthy Gwendolyn Live session normally shows:

- **Vector and ReStim connected**
- **Live voice connected**
- **Conversational**
- a live event log showing speech, proposals and execution results

A successful bounded action should show an explicit completion result such as:

`Executed: Faster.`

The conversation may continue even if no physical action is proposed.

## 10. Troubleshooting

### `OPENAI_API_KEY unavailable`

The application process cannot see the key.

- confirm the environment variable name is exactly `OPENAI_API_KEY`;
- close and restart ReStim Vector;
- if launched from an old PowerShell window, close and reopen that window;
- do not include quotation marks as part of the key value.

Check from a new PowerShell window:

```powershell
[Environment]::GetEnvironmentVariable("OPENAI_API_KEY", "User")
```

Do not share the displayed value.

### Live voice will not connect

Check:

- API billing is active;
- the API key has not been revoked;
- internet access is available;
- the configured realtime model is available;
- the browser console and ReStim Vector console show no useful error;
- corporate firewalls, VPNs or filtering software are not blocking realtime connections.

Try the push-to-talk fallback to determine whether the problem is specific to realtime voice.

### Microphone permission denied

- open the browser's site controls beside `127.0.0.1`;
- set Microphone to Allow;
- refresh the Gwendolyn page;
- check Windows **Settings → Privacy & security → Microphone**.

### Push-to-talk transcription fails

Check:

- `OPENAI_API_KEY` is available;
- API billing is active;
- the microphone produced a usable recording;
- the transcription model is available;
- the ReStim Vector console contains no HTTP or API error.

### Gwendolyn speaks but no action occurs

This can be correct.

A request will not execute when it is:

- ambiguous;
- contradictory;
- unsupported;
- over the two-action limit;
- blocked by source or safety state;
- awaiting manual approval.

Read the live event log and the pending proposal panel.

### An action reports failure after movement occurred

Do not immediately approve it again. A UI acknowledgement error can occur after the physical action has already executed. Stop, inspect the event log and report the issue with the exact message and version.

Step 12A includes the completion-path hotfix for the known `resultLabel` issue.

## 11. Security and reporting

Never include an API key in:

- a GitHub issue;
- a log excerpt;
- a screenshot;
- a configuration file committed to the repository;
- a Discord message.

Before posting logs, search them for `sk-` and other secrets.

Security concerns should follow [SECURITY.md](../SECURITY.md). General defects can use the repository's GitHub issue templates.

## 12. Cost control

OpenAI API usage is metered separately from ChatGPT subscriptions.

Practical precautions:

- review API billing before testing;
- set conservative project usage limits where available;
- disconnect live voice when finished;
- revoke unused or exposed keys;
- check usage after initial commissioning.

## 13. Uninstalling the saved key

To remove the saved Windows user key:

```powershell
[Environment]::SetEnvironmentVariable(
    "OPENAI_API_KEY",
    $null,
    "User"
)
```

Restart ReStim Vector afterwards.

---

Gwendolyn is an interpretive layer, not the safety authority. Darling and Vector remain responsible for deterministic execution, physical limits and stopping behaviour. Vector Hard Neutral remains local and absolute.
