# OCR-004 Manual Run Guide

## Unit Tests

Run from the repository root:

```powershell
C:\Users\Mohanad\.conda\envs\env311\python.exe -m pytest tests\unit -q
```

## Registry Validation

Run:

```powershell
C:\Users\Mohanad\.conda\envs\env311\python.exe scripts\validate_medical_registry.py
```

Expected registry validation output includes:

- `schema_version: 1.0`
- `enabled_test_count: 33`
- `alias_count: 184`
- `compact_alias_count: 164`
- `conflicts: none`

## Manual Baseline

Runtime OCR is manual only for OCR-004. If needed, run:

```powershell
C:\Users\Mohanad\.conda\envs\env311\python.exe scripts\run_manual_baseline.py --dataset-dir .\manual_dataset --output-root .\manual_baseline_output --lang ar --preprocessing-step enhanced --min-match-score 0.78 --y-tolerance 18 --continue-on-error
```

## Reference Baseline IDs

Before OCR-003:

```text
20260719_003800_3b7c7e52
```

After OCR-003:

```text
20260719_091953_3f463a2b
```

After OCR-003.1:

```text
20260719_184709_b9510cde
```

## Metrics To Compare

Compare any new manual run for:

- extracted row count
- expected row recall
- unexpected row count
- test_name_exact_match_rate
- complete_row_exact_match_rate
- merged row count
- result_value_exact_match_rate
- unit_exact_match_rate
- reference_range_exact_match_rate

## Expected OCR-004 Behavior

- `MCHC(MEAN CELL HB` + `CONCENTRATION)` should become one logical row.
- `RDW(RED CELL DISTRIBUTION` + `WIDTH)` should become one logical row.
- Result, unit, reference range, and flag values should remain attached to the primary row.
- Section headings, comments, narrative text, footer lines, and punctuation-only noise should remain rejected.

OCR-004 does not change OCR, preprocessing, PDF handling, Arabic/RTL handling, API behavior, KBS integration, result parsing, unit parsing, or reference-range parsing.
