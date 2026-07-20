# OCR_002_MANUAL_RUN_GUIDE

## Scope

This guide runs the OCR-002 manual baseline framework locally inside the user's Conda environment.

Runtime environment expected by the ticket:

- Conda environment: `env311`
- Python: `3.11.15`
- Runtime mode: CPU only
- PaddleOCR: `3.5.0`
- GPU execution: not wanted

## Activate Environment

Run from Windows PowerShell or Anaconda Prompt:

```powershell
conda activate env311
cd C:\Users\Mohanad\Desktop\B3basat\1
```

## Run All Four Images

```powershell
python scripts\run_manual_baseline.py --dataset-dir .\manual_dataset --output-root .\manual_baseline_output --lang ar --preprocessing-step enhanced --min-match-score 0.78 --y-tolerance 18 --continue-on-error
```

Expected output location:

```text
manual_baseline_output\<run_id>\
```

Each document should get its own directory:

```text
manual_baseline_output\<run_id>\renal_01\
manual_baseline_output\<run_id>\cbc_01\
manual_baseline_output\<run_id>\cbc_02\
manual_baseline_output\<run_id>\cbc_03\
```

## Run One Image

```powershell
python scripts\run_manual_baseline.py --dataset-dir .\manual_dataset --output-root .\manual_baseline_output --document renal_01 --lang ar --preprocessing-step enhanced --min-match-score 0.78 --y-tolerance 18
```

Other valid document IDs:

- `cbc_01`
- `cbc_02`
- `cbc_03`

## List Generated Files

```powershell
Get-ChildItem .\manual_baseline_output -Recurse |
Select-Object FullName, Length, LastWriteTime
```

## Expected Files Per Successful Document

Inside each document output directory:

- `table_rows_result.json`
- `ocr_tokens.json`
- `table_rows_result.html`
- `annotated_columns.png`
- `annotated_rows.png`
- `annotated_columns_and_rows.png`
- `preprocessing_steps\...`
- `run_metadata.json`
- `extracted_result.json`
- `comparison_report.json`
- `HUMAN_REVIEW.md`

If a document fails:

- `run_metadata.json`
- `runtime_error.txt`
- `comparison_report.json`
- `HUMAN_REVIEW.md`

At the run root:

- `SUMMARY.md`
- `summary.json`

## Optional Deterministic Unit Tests

The user's current environment does not have `pytest` installed according to the ticket.

If `pytest` is already installed, run:

```powershell
python -m pytest -q
```

If `pytest` is not installed, do not install it automatically. The following is a future optional user action and changes the Conda environment:

```powershell
python -m pip install -r requirements-dev.txt
```

Run that install command only after explicit user approval.

## What To Send Back

After a manual baseline run, send back:

- `manual_baseline_output\<run_id>\SUMMARY.md`
- `manual_baseline_output\<run_id>\summary.json`
- each document's `run_metadata.json`
- each document's `comparison_report.json`
- each document's `HUMAN_REVIEW.md`
- `runtime_error.txt` files if present
- screenshots of annotated images for visible failures

Do not edit generated output files before sending results.
