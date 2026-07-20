# OCR-008 PDF Orchestration Guide

## Scope

OCR-008 adds hardened PDF ingestion and page-level orchestration. It does not change OCR recognition, preprocessing algorithms, row reconstruction rules, medical normalization, validation, API behavior, KBS, diagnosis, frontend, database, authentication, or generated datasets.

## PDF Input Validation

PDF validation is performed before page processing:

- The file must exist.
- Empty files are rejected.
- File size is bounded by `AppSettings.pdf_max_size_bytes`.
- The first bytes must contain the `%PDF-` signature.
- PyMuPDF must be able to parse the file.
- Password-protected or encrypted PDFs are rejected with stable error codes.
- Page count must be positive and within `AppSettings.pdf_max_page_count`.
- Portable diagnostics expose file names and numeric facts, not absolute paths.

Stable error codes include `pdf_not_found`, `pdf_empty`, `invalid_pdf`, `pdf_parse_failed`, `pdf_encrypted`, `pdf_password_required`, `pdf_page_limit_exceeded`, `pdf_render_failed`, and `pdf_resource_limit_exceeded`.

## Classification

Each page is classified independently using deterministic evidence:

- extracted character count
- word count
- text block count
- embedded image coverage ratio
- printable character ratio
- page width and height

Page classifications are:

- `native_text`
- `scanned_image`
- `mixed_content`
- `empty`
- `failed`

Document classification is aggregated from page classifications as `native_text`, `scanned`, `mixed`, or `unknown`.

## Native-Text Extraction

Reliable native-text pages are extracted with PyMuPDF word geometry. Each word becomes an OCR-token-compatible `OCRToken`.

Native tokens include:

- `page_number`, 1-based
- `source_type: pdf_native_text`
- `source_reliability: native`
- `source_page_width`
- `source_page_height`
- `page_classification`
- PDF block, line, and word indices

Native text keeps Unicode content and geometry. OCR confidence is not fabricated, so native PDF token confidence is `null`.

## Scanned-Page Rendering

Scanned pages are rendered deterministically through PyMuPDF using configured limits:

- `pdf_render_dpi`, default 200
- `pdf_max_rendered_width`
- `pdf_max_rendered_height`
- `pdf_max_rendered_pixels`
- `pdf_max_total_rendered_pixels`

Rendered pages are RGB PNGs under deterministic page folders such as `pdf_pages/page_0001/page_0001.png`. Tokens from rendered pages are marked with `source_type: ocr_rasterized_pdf`.

## Mixed-Page Policy

Mixed pages use native text as the primary source when native text has sufficient content and geometry. This avoids emitting duplicate OCR/native tokens for the same page. The page records `mixed_content_native_text_selected` in warnings.

OCR-008 does not merge conflicting native and OCR values, does not average values, and does not guess missing values.

## Page Orchestration

PDF pages are processed sequentially in original order. Each page has its own:

- classification
- extraction strategy
- token extraction
- header detection
- row reconstruction
- postprocessing and validation
- page status
- warnings and errors

Headers, rows, and multiline continuations remain page-local. Rows are not merged across page boundaries.

Page statuses are:

- `success`
- `partial`
- `skipped_empty`
- `failed`

Document status is:

- `success` when no pages fail
- `partial` when at least one page succeeds and at least one page fails
- `failed` when all processable pages fail

## Provenance

Every PDF-derived row receives deterministic provenance:

- `row_id`, using `page-0001-row-0001`
- `page_number`
- `source_type`
- `source_document_type: pdf`
- `source_page_width`
- `source_page_height`
- `page_classification`
- `page_status`

Flattened document rows preserve this same page provenance.

## Output Structure

PDF JSON output contains document-level fields, page records, and flattened rows:

```json
{
  "document_type": "pdf",
  "document_status": "partial",
  "page_count": 3,
  "successful_page_count": 2,
  "failed_page_count": 1,
  "classification": "mixed",
  "pages": [],
  "rows": []
}
```

Image JSON output remains backward-compatible and does not gain empty PDF provenance keys.

## HTML Output

PDF HTML output adds a document summary and groups rows by page. Failed pages show stable error codes without stack traces. RTL row display remains supported through the existing OCR-007 HTML direction handling.

Image HTML output remains unchanged and does not show a page column.

## Temporary Files

OCR-008 does not create hidden temporary copies of the input PDF. Rendered page images are retained only as explicit output artifacts in deterministic page folders for diagnostics and reproducibility. The original PDF is never modified.

## Known Limitations

- PDF routing still depends on the existing file-type detector, which recognizes PDFs by extension before content validation.
- Mixed pages use a single primary source; alternate OCR/native evidence is not merged.
- Native PDF text is only as reliable as the embedded text and geometry.
- OCR-008 does not add perspective correction for photographed documents.
- OCR-008 does not add diagnosis, KBS, frontend, database, authentication, cloud storage, or runtime benchmarking.
