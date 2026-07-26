# Release Notes — Step 18A13.2

This hotfix makes Return to score source-aware and makes transition logging automatic and verifiable.

Return to score now supports indexed HWL, transformed HWL and the current Vector funscript. The return target is shown in the Howl interface with source type, title and remembered position.

Every source transition creates a durable JSONL entry in the runtime data folder. Manual commissioning observations remain available and are appended to the same log.
