# Darling Step 12A Hotfix — Gwendolyn completion payload

## Fix

Corrected the Gwendolyn Live completion callback after a bounded action executes.
The Step 12 page referenced undefined JavaScript names `resultLabel` and
`resultSummary` while constructing the realtime function-call output.

The action could therefore complete locally, but the acknowledgement path would
report a failure and make the proposal appear retryable. The callback now reads
`result.label` and `result.summary` from the successful local action response.

## Safety relevance

This prevents a successfully executed action from being presented as failed and
then accidentally repeated by the operator.

## Scope

No motion, Vector mapping, limits, source selection, live arming, or Hard Neutral
behaviour was changed.
