# Project Gwendolyn — G0.3 Step 1

Adds push-to-talk transcription to the existing live AI proposal panel.

Flow:

```text
hold button
→ browser microphone recording
→ release button
→ OpenAI transcription
→ editable instruction field
→ stop
```

The transcription step does not request an AI proposal and cannot execute a Vector action.
The operator must still press **Ask Gwendolyn**, review the validated proposal, and then execute it manually.

Safety and privacy boundaries:

- recording is limited to 30 seconds in the browser;
- upload is limited to 10 MB at the local API;
- audio is held only in memory and is not saved by Vector;
- missing permission, silence, timeout, API errors, and unsupported browsers cause no action;
- the API key remains server-side in `OPENAI_API_KEY`;
- the transcription model can be overridden with `OPENAI_TRANSCRIBE_MODEL`.
