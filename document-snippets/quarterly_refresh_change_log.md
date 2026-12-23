# Quarterly refresh: dated change log and re-work triggers

Status: tier A (assumed). Log opened 2026-12-23. Dates are as stated by each source.

## Dated changes found
| Date | Source change | Affected modules | Action |
|---|---|---|---|
| 2026-04-22 | EPA released the 2026 interim PFAS destruction and disposal guidance (trade press says April 20); it updates the 2024 guidance using data through September 2025 | PFAS destruction balance, submission qualification | Method names used so far (OTM-45, OTM-50, fluorine balance, "adequate destruction") come from the April 2026 text; recheck at each docket update |
| 2026-04-28 | Federal Register notice opens public comment, docket EPA-HQ-OLEM-2020-0527 | PFAS destruction balance | Watch the docket |
| 2026-12-14 | EPA announced $6.5 million across five PFAS destruction research grants that may inform the guidance | PFAS destruction balance | Watch for results |
| 2025-04 to 2025-08 | First EPA-permitted ocean alkalinity trial: approved April 2025, injection cut from 200 to at most 50 metric tons, field work August 2025 | Corridor limits, scale transfer map | No alkalinity corridor exists yet; none may be derived from this alone |
| not established | Digital-twin ocean releases | Data contract | No dated release found on 2026-12-23; stays open |

## Triggers for re-work
1. A named method is added, removed or redefined in the PFAS guidance: re-open the PFAS destruction balance and mark qualification results for it UNRESOLVED until reviewed.
2. The definition of destruction, mineralisation or mass balance changes: same.
3. A trial or paper reports a measurable endpoint or limit for a corridor variable: re-open corridor candidates; do not adopt limits from one trial.
4. A twin or forcing release changes fields, provenance or state names: bump the data contract version and re-run the validator.
5. A cited source is corrected or withdrawn: re-open every module that used it.
6. A new scale or site is targeted: run the scale transfer map first.
7. Calendar: quarterly reviews on 2027-03-23, 2027-06-23, 2027-09-23, 2027-12-23.
Outer bound: EPA must review the guidance at least every three years, so a further update is due by about April 2029.

## Rules
- Earlier results are never rewritten; a changed basis opens a material-change review and the dependent result is UNRESOLVED until it closes.
- One trade-news report says EPA committed to annual review; EPA's own text found says every three years at most. Treat annual review as unconfirmed.
- The guidance sets no regulatory requirement.
