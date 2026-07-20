# OCR-008 Runtime PDF Test Pack

This folder contains a small synthetic runtime pack for manually exercising OCR-008 PDF ingestion. It does not use real patient data and does not run the full generated dataset.

## Commands

Generate only:

```powershell
C:\Users\Mohanad\.conda\envs\env311\python.exe runtime_pdf_test_pack\generate_pdf_test_pack.py
```

Generate and run all:

```powershell
C:\Users\Mohanad\.conda\envs\env311\python.exe runtime_pdf_test_pack\run_pdf_test_pack.py --continue-on-error
```

Run only native English:

```powershell
C:\Users\Mohanad\.conda\envs\env311\python.exe runtime_pdf_test_pack\run_pdf_test_pack.py --only native_english_single --skip-generate
```

Run only scanned Arabic:

```powershell
C:\Users\Mohanad\.conda\envs\env311\python.exe runtime_pdf_test_pack\run_pdf_test_pack.py --only scanned_arabic_single --skip-generate --lang ar
```

## Folder Structure

- `generate_pdf_test_pack.py` creates deterministic PDFs under `generated_inputs/`.
- `run_pdf_test_pack.py` calls the real `pipeline.run_pipeline` OCR-008 entry point.
- `generated_inputs/` contains six PDFs and `expected_manifest.json`.
- `generated_outputs/<pdf_stem>/` contains normal pipeline JSON, HTML, token output, and page artifacts.
- `generated_outputs/RUNTIME_SUMMARY.md` is the human summary.
- `generated_outputs/runtime_summary.json` is the machine-readable summary.

Generated folders are local-only, ignored by Git, and should be regenerated rather than committed.

## Generated PDFs

- `native_english_single.pdf`: native selectable English CBC table.
- `scanned_english_single.pdf`: English table rendered as an embedded image and expected to use PaddleOCR.
- `native_arabic_single.pdf`: documented mixed/native fallback because local PyMuPDF extraction did not reliably preserve native Arabic glyphs; Arabic rows remain logical Unicode in the manifest and visual layer.
- `scanned_arabic_single.pdf`: Arabic diabetes table rendered as an image and expected to use PaddleOCR.
- `mixed_multi_page.pdf`: native English page, scanned Arabic page, empty notes page, and another native English page.
- `partial_failure_or_edge_case.pdf`: usable native page plus blank/non-table pages.

## Runtime Notes

Native PDFs should run without PaddleOCR because OCR-008 can extract native PDF text. Scanned PDFs require PaddleOCR because they exercise the rasterized PDF OCR path. Expected duration depends on PaddleOCR startup, but the pack is intentionally small.

The generator uses PyMuPDF and Pillow from the existing environment. It discovers a system font for scanned Arabic rendering and does not copy, install, or redistribute font files.

## What To Check

Review `generated_outputs/RUNTIME_SUMMARY.md` first. Then inspect each PDF folder for:

- `table_rows_result.json`
- `ocr_tokens.json`
- `table_rows_result.html`
- safe textual diagnostics for scanned pages; rendered page images are cleaned unless local debug image saving is explicitly enabled

The runner checks page count, page order, classification family, page status, source type, minimum row count, provenance fields, unique row IDs, and absence of invented rows on empty pages. OCR text differences are reported conservatively and are not treated as hard failures unless structure breaks.

## Failure Report Template

```text
pdf:
page_number:
expected classification:
actual classification:
page status:
extraction strategy:
expected rows:
actual rows:
source_type:
error code/message:
notes:
```
