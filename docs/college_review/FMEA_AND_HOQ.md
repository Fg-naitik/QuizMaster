# Module-Mapped FMEA and House of Quality

## FMEA method

Risk Priority Score (RPN) is calculated as:

```text
RPN = Severity × Occurrence × Detection
```

All three factors use 1–10 whole-number ratings. The audited register contains 13 `proposed_template` records, not observed failures. A residual/revised RPN is only accepted by the application after an Admin supplies a corrective action and verification notes. The original RPN remains intact and the reassessment history is append-only.

| Evidence state | Meaning |
| --- | --- |
| Proposed template | Academic risk hypothesis awaiting operational evidence. |
| Observed issue | Admin-recorded operational issue with evidence. |
| Verified reassessment | Corrective action, support/evidence, and verification notes are recorded. |

## House of Quality method

The proposed matrix maps CTQs to implementation modules with relationship strengths 9 (strong), 3 (medium), 1 (weak), or 0 (none). A technical priority is calculated with:

```text
Technical priority = SUM(CTQ importance × relationship strength)
```

This prioritizes implementation discussion; it is not an operational performance score. The assigned quality objective remains pending confirmation.
