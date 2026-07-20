# OCR-009 Manual Runtime Guide

Use the OCR-008 runtime PDF pack to inspect OCR-009 quality output. Do not install packages and do not run the full generated dataset.

## Run All Runtime PDFs

```powershell
C:\Users\Mohanad\.conda\envs\env311\python.exe runtime_pdf_test_pack\run_pdf_test_pack.py --continue-on-error
```

## Rerun Scanned Arabic Only

```powershell
C:\Users\Mohanad\.conda\envs\env311\python.exe runtime_pdf_test_pack\run_pdf_test_pack.py --only scanned_arabic_single --skip-generate --lang ar
```

## What To Check

Open:

- `runtime_pdf_test_pack\generated_outputs\RUNTIME_SUMMARY.md`
- `runtime_pdf_test_pack\generated_outputs\runtime_summary.json`
- each document folder's `table_rows_result.json`
- each document folder's `table_rows_result.html`

Required checks:

- Structural PASS/PARTIAL/FAIL remains visible and separate from quality grade.
- `document_quality.grade` and `document_quality.score` appear.
- Review item count appears in the runtime summary.
- PDF pages include `page_quality`.
- Scanned Arabic rows use OCR token source confidence when PaddleOCR provides it.
- Native rows retain `source: null` and `availability: source_not_applicable`.
- Low-confidence fields appear in row quality reasons and review queue ordering.
- RTL comparator normalization is reported with `rtl_comparator_normalized` when applicable.
- Review queue ordering is stable across repeated runs.
- No rows or values are guessed.

## Failure Report Template

```text
pdf:
page_number:
row_id:
structural label:
document_quality:
page_quality:
row_quality:
review_queue item:
expected behavior:
actual behavior:
notes:
```

## Not Covered

OCR-009 does not add diagnosis, KBS, frontend, API, database, authentication, OCR model changes, preprocessing changes, or generated dataset changes.
