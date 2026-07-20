# OCR-008 Manual Runtime Guide

OCR-008 uses the existing manual runner and pipeline. It does not require new CLI flags.

## Environment

Activate the existing environment. Do not install packages.

```powershell
C:\Users\Mohanad\.conda\envs\env311\python.exe --version
```

CPU-only execution is expected. The runner already accepts `--lang ar` or `--lang en`.

## Single-Page Native-Text PDF

```powershell
C:\Users\Mohanad\.conda\envs\env311\python.exe scripts\run_manual_baseline.py `
  --dataset-dir .\manual_dataset `
  --output-root .\manual_baseline_output `
  --lang en `
  --preprocessing-step enhanced `
  --min-match-score 0.78 `
  --y-tolerance 18 `
  --document-id native_pdf_sample `
  --continue-on-error
```

Expected checks:

- `table_rows_result.json` contains `document_type: "pdf"`.
- Page 1 classification is `native_text`.
- Rows have `page_number: 1`.
- Native tokens have `source_type: "pdf_native_text"` and `confidence: null`.

## Single-Page Scanned PDF

```powershell
C:\Users\Mohanad\.conda\envs\env311\python.exe scripts\run_manual_baseline.py `
  --dataset-dir .\manual_dataset `
  --output-root .\manual_baseline_output `
  --lang en `
  --preprocessing-step enhanced `
  --min-match-score 0.78 `
  --y-tolerance 18 `
  --document-id scanned_pdf_sample `
  --continue-on-error
```

Expected checks:

- Page classification is `scanned_image`.
- Page extraction strategy is `ocr_rasterized_pdf`.
- Output contains `pdf_pages\page_0001\page_0001.png`.
- Rows and tokens retain `page_number: 1`.

## Multi-Page PDF

```powershell
C:\Users\Mohanad\.conda\envs\env311\python.exe scripts\run_manual_baseline.py `
  --dataset-dir .\manual_dataset `
  --output-root .\manual_baseline_output `
  --lang en `
  --preprocessing-step enhanced `
  --min-match-score 0.78 `
  --y-tolerance 18 `
  --document-id multipage_pdf_sample `
  --continue-on-error
```

Expected checks:

- `pages` are ordered by page number.
- Row IDs follow `page-0001-row-0001`.
- Headers and multiline rows do not merge across page boundaries.
- `successful_page_count` and `failed_page_count` match the page records.

## Arabic PDF

```powershell
C:\Users\Mohanad\.conda\envs\env311\python.exe scripts\run_manual_baseline.py `
  --dataset-dir .\manual_dataset `
  --output-root .\manual_baseline_output `
  --lang ar `
  --preprocessing-step enhanced `
  --min-match-score 0.78 `
  --y-tolerance 18 `
  --document-id arabic_pdf_sample `
  --continue-on-error
```

Expected checks:

- Arabic text remains UTF-8 in JSON.
- HTML displays RTL rows with existing OCR-007 direction handling.
- Arabic/Persian digit normalization remains limited to normalized and parsed fields.
- Raw OCR/native text is not corrected or guessed.

## Empty Or Non-Table Page

```powershell
C:\Users\Mohanad\.conda\envs\env311\python.exe scripts\run_manual_baseline.py `
  --dataset-dir .\manual_dataset `
  --output-root .\manual_baseline_output `
  --lang en `
  --preprocessing-step enhanced `
  --min-match-score 0.78 `
  --y-tolerance 18 `
  --document-id pdf_with_cover_or_blank_page `
  --continue-on-error
```

Expected checks:

- Empty or cover pages have `status: "skipped_empty"` when no table tokens are available.
- No medical rows are manufactured for cover pages, notes, signatures, or blank pages.
- Later pages still process.

## Output Files

For each processed PDF document, inspect:

- `table_rows_result.json`
- `ocr_tokens.json`
- `table_rows_result.html`
- `pdf_pages\page_0001\page_0001.png` for scanned pages

JSON checks:

- `document_type`
- `document_status`
- `page_count`
- `successful_page_count`
- `failed_page_count`
- `classification`
- `pages`
- flattened `rows`
- row `page_number`
- token `source_type`

HTML checks:

- Document status summary is visible.
- Rows are grouped by page.
- Failed pages show safe error codes.
- Stack traces are not shown.
- RTL content still displays correctly.

## Failure Report Template

```text
document_id:
input_pdf:
page_number:
expected classification:
actual classification:
page status:
extraction strategy:
expected row:
actual row:
row page_number:
source_type:
error code:
notes:
```

## Not Required

Do not run the full generated synthetic dataset for OCR-008 verification. Do not initialize PaddleOCR unless intentionally doing manual runtime OCR outside Codex validation.
