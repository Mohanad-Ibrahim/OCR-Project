# OCR-004.1 Manual Run Guide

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

## Manual Baseline

Runtime OCR is manual only for OCR-004.1. If needed, run:

```powershell
C:\Users\Mohanad\.conda\envs\env311\python.exe scripts\run_manual_baseline.py --dataset-dir .\manual_dataset --output-root .\manual_baseline_output --lang ar --preprocessing-step enhanced --min-match-score 0.78 --y-tolerance 18 --continue-on-error
```

## Runtime Defect To Verify

Latest failing baseline:

```text
20260719_192006_cadf7810
```

Confirmed false merge:

```text
WBCCOUNT
DIFFERENTIALCOUNT
```

Expected behavior after OCR-004.1:

- `WBCCOUNT` remains its own row.
- `WBCCOUNT` normalizes to `White Blood Cells / Leukocytes`.
- `DIFFERENTIALCOUNT` is classified as a section heading and rejected.
- No final row or raw merged name contains `WBCCOUNT DIFFERENTIALCOUNT`.

OCR/preprocessing/PDF/API/KBS behavior is unchanged.
