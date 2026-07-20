# OCR-005 Manual Run Guide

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

Runtime OCR is manual only for OCR-005. If needed, run:

```powershell
C:\Users\Mohanad\.conda\envs\env311\python.exe scripts\run_manual_baseline.py --dataset-dir .\manual_dataset --output-root .\manual_baseline_output --lang ar --preprocessing-step enhanced --min-match-score 0.78 --y-tolerance 18 --continue-on-error
```

## Reference Baseline IDs

Before OCR-004.1:

```text
20260719_192006_cadf7810
```

After OCR-004.1:

```text
20260719_194727_caf820c7
```

## Expected Review Signals

After manual rerun, check:

- `renal_01`: Blood Urea Nitrogen raw range `.5-20` should preserve raw text and emit `ambiguous_leading_decimal`.
- `cbc_03`: Hematocrit raw result `62` should remain numeric `62` but emit `critically_low_result_confidence` when field confidence is approximately `0.359`.
- `cbc_03`: corrupted values such as `SRNN` should remain raw and not parse as numeric.
- `cbc_03`: numeric-only unit `8` should emit `numeric_only_unit` and `field_alignment_suspected`.
- `cbc_03`: malformed range `1.54.5` should emit `malformed_reference_range`.

OCR/preprocessing/PDF/API/KBS behavior is unchanged.
