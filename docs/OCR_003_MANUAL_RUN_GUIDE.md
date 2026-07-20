# OCR-003 Manual Run Guide

## Purpose

OCR-003 changes only postprocessing behavior for safe medical test-name normalization and rejection of clear non-result rows.

Use this guide only after the deterministic tests pass. Do not use this ticket to rerun OCR automatically.

## Baseline To Compare Against

Compare any new manual run against OCR-002 baseline run:

```text
20260719_003800_3b7c7e52
```

## Windows Manual Command

Run from the repository root with the existing Conda environment interpreter:

```powershell
C:\Users\Mohanad\.conda\envs\env311\python.exe scripts\run_manual_baseline.py --dataset-dir .\manual_dataset --output-root .\manual_baseline_output --lang ar --preprocessing-step enhanced --min-match-score 0.78 --y-tolerance 18 --continue-on-error
```

Do not rely on an unqualified `python` command for the manual rerun.

## Expected OCR-003 Changes

- `ALBUMIN` should normalize to `Albumin`, not `Albumin/Globulin Ratio`.
- `INORGANIC PHOSPHORUS` should normalize to `Inorganic Phosphorus`.
- `Haemotocrit` and `PACKED CELLS VOLUME` should normalize to `Hematocrit`.
- `MCHC` and `MCHC(MEAN CELL HB` should normalize to `Mean Corpuscular Hemoglobin Concentration`.
- `Neutrophils #`, `Lymphocytes #`, `Monocytes #`, `Eosinophils #`, and `Basophils #` should normalize to absolute-count names.
- `Comments`, `End Of Report`, known section headings, and punctuation-only OCR noise should not be returned as medical-result rows.

## Unchanged Scope

OCR-003 does not change OCR, preprocessing, PDF handling, layout reconstruction, header detection, column boundaries, reference-range parsing, API behavior, KBS integration, or GPU behavior.
