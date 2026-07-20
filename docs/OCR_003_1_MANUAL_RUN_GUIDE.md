# OCR-003.1 Manual Run Guide

## Registry Validation

Run from the repository root:

```powershell
C:\Users\Mohanad\.conda\envs\env311\python.exe scripts\validate_medical_registry.py
```

Expected output includes:

- `schema_version: 1.0`
- enabled test count
- alias count
- compact alias count
- `conflicts: none`

## Unit Tests

Run:

```powershell
C:\Users\Mohanad\.conda\envs\env311\python.exe -m pytest tests\unit -q
```

These tests do not initialize PaddleOCR.

## Manual Four-Image Baseline

Runtime OCR is manual only for this ticket. If needed, run:

```powershell
C:\Users\Mohanad\.conda\envs\env311\python.exe scripts\run_manual_baseline.py --dataset-dir .\manual_dataset --output-root .\manual_baseline_output --lang ar --preprocessing-step enhanced --min-match-score 0.78 --y-tolerance 18 --continue-on-error
```

## Previous Baseline IDs

Before OCR-003:

```text
20260719_003800_3b7c7e52
```

After OCR-003:

```text
20260719_091953_3f463a2b
```

## Metrics To Compare

Compare any new manual run against the prior baselines for:

- `test_name_exact_match_rate`
- `expected_row_recall`
- `unexpected_row_count`
- `complete_row_exact_match_rate`

## Scope Reminder

OCR-003.1 changes only the medical test-name registry and postprocessing normalization source. It does not change OCR, preprocessing, PDF handling, layout reconstruction, result-value parsing, reference-range parsing, API behavior, KBS rules, or OCR-004 work.
