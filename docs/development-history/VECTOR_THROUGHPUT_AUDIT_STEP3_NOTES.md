# Vector Throughput Audit Step 3

Fixes the P0 response-test selector race discovered during live testing.

The periodic browser status refresh previously restored the dropdown to the active server value after the user selected a new rate but before Apply rate was processed. The selector now retains a pending (dirty) choice until it is applied. The UI explicitly reports “Selected rate not yet applied,” and Immediate is displayed by name rather than as 1000%/s after acceptance.

No signal-generation, transport, or safety behaviour changed.
