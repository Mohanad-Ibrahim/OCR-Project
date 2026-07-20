# OCR-007 Manual Runtime Guide

OCR-007 does not require a special runner. Use the existing manual baseline command with an Arabic or bilingual dataset.

## Required Environment

- Windows with Python 3.11.
- Existing project dependencies already installed.
- CPU-only OCR is expected and supported.
- Do not install, upgrade, downgrade, or uninstall packages for this check.

Example:

```powershell
python scripts\run_manual_baseline.py `
  --dataset-dir .\manual_dataset `
  --output-root .\manual_baseline_output `
  --lang ar `
  --preprocessing-step enhanced `
  --min-match-score 0.78 `
  --y-tolerance 18 `
  --continue-on-error
```

For a limited deterministic subset:

```powershell
python scripts\run_manual_baseline.py `
  --dataset-dir .\generated_lab_dataset `
  --output-root .\generated_lab_test_output `
  --lang ar `
  --preprocessing-step auto `
  --min-match-score 0.78 `
  --y-tolerance 18 `
  --max-documents 8 `
  --continue-on-error
```

## What To Inspect

Review `table_rows_result.json` for:

- Raw Arabic OCR text preserved in `raw_text`, `cells`, and validation `raw` fields.
- Parsed Arabic/Persian digits reflected only in `normalized_text` and parsed numeric values.
- Row `language`, `direction`, and `mixed_script` diagnostics.
- Arabic aliases resolving to canonical test names.
- Low-confidence and validation warnings unchanged except where Arabic text is now parseable or recognizable.

Review `table_rows_result.html` for:

- UTF-8 Arabic rendering.
- `dir="rtl"` on Arabic rows/cells.
- Latin abbreviations such as `HbA1c`, `WBC`, and `C-Peptide` displayed without character reversal.

## Tiny Arabic Sample

If `generated_lab_dataset\manifest.json` is available, select a tiny subset by document id. Do not run all generated files.

Example:

```powershell
python scripts\run_manual_baseline.py `
  --dataset-dir .\generated_lab_dataset `
  --output-root .\generated_lab_test_output `
  --lang ar `
  --preprocessing-step auto `
  --min-match-score 0.78 `
  --y-tolerance 18 `
  --document-id cbc_ar_simple_001_clean `
  --document-id cbc_ar_bordered_001_mixed_hard `
  --document-id diabetes_ar_simple_001_clean `
  --document-id diabetes_ar_simple_001_perspective_light `
  --continue-on-error
```

Expected Arabic CBC checks:

- Arabic test names appear in logical readable order.
- Numbers are not reversed.
- Result, unit, and range map to the correct semantic fields.
- Canonical English names are available separately.
- Headings and comments are excluded.
- JSON contains logical Arabic Unicode.
- HTML displays RTL correctly.

Expected Arabic diabetes names:

- `سكر الدم الصائم`
- `سكر الدم العشوائي`
- `سكر الدم بعد الطعام`
- `السكر التراكمي`
- `متوسط السكر التقديري`
- `الإنسولين الصائم`
- `الببتيد سي`

All should preserve their values, units, and ranges.

## Failure Report Template

```text
document_id:
input_path:
expected row:
actual row:
raw_text:
cells:
validation warnings:
direction metadata:
notes:
```

## Not Covered

OCR-007 does not add KBS, diagnosis, API, frontend, PDF, preprocessing, or OCR engine changes. Those remain future scope.
