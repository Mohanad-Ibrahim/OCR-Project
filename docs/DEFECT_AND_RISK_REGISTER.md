# DEFECT_AND_RISK_REGISTER

## Severity Scale

- `Critical`: likely to break core extraction correctness or create severe privacy / data-integrity failure
- `High`: serious functional, portability, privacy, or architecture weakness
- `Medium`: meaningful weakness with narrower blast radius
- `Low`: documentation, hygiene, or smaller design issue

## Prioritized Summary

| ID | Severity | Category | Exact file / area | Status |
| --- | --- | --- | --- | --- |
| `OCR-001-F001` | Critical | PDF layout / coordinates | `input/pdf_loader.py` | Confirmed fact |
| `OCR-001-F002` | High | API state isolation | `api.py`, `pipeline.py` | Confirmed fact |
| `OCR-001-F003` | High | Privacy / retention | `api.py`, `pipeline.py` | Confirmed fact |
| `OCR-001-F004` | High | Async / concurrency | `api.py` | Confirmed fact |
| `OCR-001-F005` | High | API / product inconsistency | `api.py` | Confirmed fact |
| `OCR-001-F006` | High | External dependency / portability | `api.py` | Confirmed fact |
| `OCR-001-F007` | High | Environment reproducibility | `requirements.txt`, multiple files | Confirmed fact |
| `OCR-001-F008` | High | Validation gap | `postprocessing/validators.py` | Confirmed fact |
| `OCR-001-F009` | High | Arabic / RTL correctness | `layout/line_reconstructor.py` | Confirmed fact |
| `OCR-001-F010` | High | Multi-table / repeated-header handling | `layout/header_detector.py`, `layout/row_builder.py` | Confirmed fact |
| `OCR-001-F011` | High | Multi-line row handling | `layout/row_builder.py` | Confirmed fact |
| `OCR-001-F012` | Medium | Hidden OCR exceptions | `ocr/paddle_engine.py` | Confirmed fact |
| `OCR-001-F013` | Medium | Internal path exposure | `api.py` | Confirmed fact |
| `OCR-001-F014` | Medium | Upload validation | `api.py` | Confirmed fact |
| `OCR-001-F015` | Medium | PHI leakage to logs | `ocr/paddle_engine.py`, `pipeline.py` | Confirmed fact |
| `OCR-001-F016` | Medium | Repository hygiene | Git-tracked outputs and missing root `.gitignore` | Confirmed fact |
| `OCR-001-F017` | Medium | Confidence propagation | `api.py`, `adapters/kbs_adapter.py` | Confirmed fact |
| `OCR-001-F018` | Medium | KBS semantic loss | `adapters/kbs_adapter.py` | Confirmed fact |
| `OCR-001-F019` | Medium | Test coverage / baseline absence | whole repository | Confirmed fact |
| `OCR-001-F020` | Medium | Shared OCR engine thread safety | `api.py` | Hypothesis |

## Findings

### `OCR-001-F001`

- Severity: `Critical`
- Category: `PDF layout / coordinates`
- Exact file: `input/pdf_loader.py`
- Exact function or code area: `load_pdf_pages_as_tokens()` (`input/pdf_loader.py:98-190`), `offset_tokens_y()` (`input/pdf_loader.py:193-229`)
- Status: `Confirmed fact`
- Description: scanned PDF pages are rendered at `300 DPI`, so OCR token coordinates are in rendered-image pixels, while digital PDF tokens remain in PDF page units. The code then merges both coordinate systems into one token stream. In addition, page separation uses `page.rect.height + 1000`, where `page.rect.height` is in PDF units, not rendered-image pixels.
- Failure scenario: two scanned pages can overlap vertically after offsetting, and mixed digital/scanned pages can share incompatible x/y scales. This can corrupt line grouping, header detection, column inference, and row assignment.
- User impact: multi-page or mixed-layout PDF extraction can return incorrect rows or silently mixed rows from different pages.
- Academic impact: any future accuracy evaluation on PDFs will be invalid because the coordinate system is inconsistent by design.
- Recommended future ticket: `OCR-002: Normalize PDF coordinate systems, apply page-level segmentation, and isolate header detection per page or per table`

### `OCR-001-F002`

- Severity: `High`
- Category: `API state isolation`
- Exact file: `api.py`, `pipeline.py`
- Exact function or code area: `api.py:25-26`, `api.py:129-140`, `pipeline.py:27-28`, `pipeline.py:111-156`
- Status: `Confirmed fact`
- Description: every API request writes pipeline outputs into the same shared directory `table_row_building_output1` and reuses the same fixed filenames such as `table_rows_result.json`, `ocr_tokens.json`, and `annotated_rows.png`.
- Failure scenario: concurrent or sequential users overwrite each other's results and can observe stale or cross-request artifacts.
- User impact: incorrect output files, accidental disclosure of prior report data, and nondeterministic debugging evidence.
- Academic impact: reproducibility and experiment isolation are broken because outputs are not namespaced per run.
- Recommended future ticket: `OCR-002: Introduce per-run output directories with explicit retention policy`

### `OCR-001-F003`

- Severity: `High`
- Category: `Privacy / retention`
- Exact file: `api.py`, `pipeline.py`
- Exact function or code area: `api.py:196-201`, `api.py:271-272`, `pipeline.py:111-156`
- Status: `Confirmed fact`
- Description: uploaded files are saved under `uploads/` and never deleted. Generated JSON, HTML, and annotated images are also retained on disk.
- Failure scenario: a medical report remains stored after the response is returned, and its derived artifacts remain readable on disk.
- User impact: medical-report privacy risk and disk-growth risk.
- Academic impact: later experiments may accidentally consume stale patient artifacts.
- Recommended future ticket: `OCR-002: Add explicit upload cleanup and output-retention controls`

### `OCR-001-F004`

- Severity: `High`
- Category: `Async / concurrency`
- Exact file: `api.py`
- Exact function or code area: `analyze_file()` (`api.py:154-269`)
- Status: `Confirmed fact`
- Description: the FastAPI endpoint is declared `async` but directly executes blocking file I/O and OCR pipeline work inside the event loop.
- Failure scenario: concurrent API requests can block one another, increase latency, and amplify collisions around shared output state.
- User impact: slow or stalled API behavior under concurrent traffic.
- Academic impact: API benchmarking results will be misleading because the concurrency model is unsound.
- Recommended future ticket: `OCR-002: Move blocking OCR work out of the async event loop and add isolation around request-scoped artifacts`

### `OCR-001-F005`

- Severity: `High`
- Category: `API / product inconsistency`
- Exact file: `api.py`
- Exact function or code area: `ALLOWED_EXTENSIONS` (`api.py:38-47`)
- Status: `Confirmed fact`
- Description: the core pipeline supports PDFs through `input/file_detector.py` and `input/pdf_loader.py`, but the API rejects `.pdf` by configuration.
- Failure scenario: a user can process a PDF in the pipeline layer but receives `400 Unsupported file type` through the API.
- User impact: inconsistent feature availability between CLI and API.
- Academic impact: feature-comparison experiments between interfaces become invalid.
- Recommended future ticket: `OCR-002: Align API input policy with actual pipeline capabilities`

### `OCR-001-F006`

- Severity: `High`
- Category: `External dependency / portability`
- Exact file: `api.py`
- Exact function or code area: `KBS_TESTS_PATH` and `load_kbs_tests()` (`api.py:35`, `api.py:66-77`)
- Status: `Confirmed fact`
- Description: the API depends on `../medical_expert_system/knowledge_base/tests.json`, which is outside this repository and undocumented inside repository files.
- Failure scenario: the API can import and even OCR successfully, but request handling fails with `FileNotFoundError` when the sibling project is absent or laid out differently.
- User impact: the API is not self-contained and may fail on a fresh checkout.
- Academic impact: reproducibility and portability are poor because an undeclared external dataset / rules file is required.
- Recommended future ticket: `OCR-002: Vendor or formally configure KBS metadata as an explicit dependency`

### `OCR-001-F007`

- Severity: `High`
- Category: `Environment reproducibility`
- Exact file: `requirements.txt` plus multiple importing modules
- Exact function or code area: `requirements.txt:1-4`, `api.py:1-2`, `input/pdf_loader.py:3`, `generateTests.py:1-7`
- Status: `Confirmed fact`
- Description: `requirements.txt` declares only `numpy`, `opencv-python`, `paddleocr`, and `paddlepaddle`, while the repository also imports FastAPI, PyMuPDF, Pillow, fpdf, arabic-reshaper, and python-bidi. `uvicorn` and `python-multipart` are needed for the API but are also undeclared.
- Failure scenario: a user installs only `requirements.txt` and then cannot run the API, PDF flow, or synthetic test generator.
- User impact: installation failures and partial functionality with no documented explanation.
- Academic impact: the environment is not reproducible from repository files alone.
- Recommended future ticket: `OCR-002: Declare complete runtime and optional dependency groups with versions`

### `OCR-001-F008`

- Severity: `High`
- Category: `Validation gap`
- Exact file: `postprocessing/validators.py`
- Exact function or code area: `is_valid_reference_range()` (`postprocessing/validators.py:52-71`)
- Status: `Confirmed fact`
- Description: the function returns `True` for every non-matching value because the final line is `return True`.
- Failure scenario: malformed or nonsensical reference ranges pass validation and are reported as valid.
- User impact: downstream consumers cannot trust the `reference_range` validation result.
- Academic impact: any reported validation quality for reference ranges is overstated by design.
- Recommended future ticket: `OCR-002: Implement real reference-range validation and structured parsing`

### `OCR-001-F009`

- Severity: `High`
- Category: `Arabic / RTL correctness`
- Exact file: `layout/line_reconstructor.py`
- Exact function or code area: `group_tokens_into_lines()` (`layout/line_reconstructor.py:5-40`)
- Status: `Confirmed fact`
- Description: line reconstruction always sorts tokens by ascending `cx`, which is a left-to-right ordering rule. No RTL-aware reordering exists.
- Failure scenario: Arabic multi-token headers such as test-name columns or reference labels can be reconstructed in reversed word order, reducing header-match quality and corrupting cell text.
- User impact: Arabic reports may be parsed less accurately even when OCR boxes are otherwise correct.
- Academic impact: Arabic benchmarking would under-measure the true OCR model quality because layout reconstruction introduces script-specific errors.
- Recommended future ticket: `OCR-002: Add RTL-aware line reconstruction and mixed-script ordering tests`

### `OCR-001-F010`

- Severity: `High`
- Category: `Multi-table / repeated-header handling`
- Exact file: `layout/header_detector.py`, `layout/row_builder.py`
- Exact function or code area: `detect_header_columns()` (`layout/header_detector.py:140-206`), `build_table_rows()` (`layout/row_builder.py:116-142`)
- Status: `Confirmed fact`
- Description: the document receives one global header detection result, and row building skips only that single header line. Later headers are not treated specially.
- Failure scenario: repeated headers on later pages or later tables can be emitted as data rows, and tables with different column layouts are forced into one shared column model.
- User impact: multiple-table reports and multi-page lab bundles can return false rows or misassigned cells.
- Academic impact: layout robustness across realistic reports cannot be evaluated honestly until table segmentation exists.
- Recommended future ticket: `OCR-002: Add table segmentation and repeated-header suppression`

### `OCR-001-F011`

- Severity: `High`
- Category: `Multi-line row handling`
- Exact file: `layout/row_builder.py`
- Exact function or code area: `build_row_from_line()` (`layout/row_builder.py:59-94`), `is_valid_table_row()` (`layout/row_builder.py:97-113`), `build_table_rows()` (`layout/row_builder.py:116-142`)
- Status: `Confirmed fact`
- Description: one output row is built from exactly one reconstructed line. No row-merging stage exists for wrapped test names, split reference ranges, or continuation lines.
- Failure scenario: a long test name on one line and its numeric value on the next line can become two invalid fragments or one incomplete row.
- User impact: common lab-report line wrapping causes missing or partial results.
- Academic impact: extracted-row recall will be systematically low on real-world multi-line tables.
- Recommended future ticket: `OCR-002: Introduce row-merging heuristics and continuation-line handling`

### `OCR-001-F012`

- Severity: `Medium`
- Category: `Hidden OCR exceptions`
- Exact file: `ocr/paddle_engine.py`
- Exact function or code area: `run_paddle_ocr()` (`ocr/paddle_engine.py:114-132`)
- Status: `Confirmed fact`
- Description: every exception from the modern `predict()` path is swallowed silently, and only the legacy path's error becomes visible if that also fails.
- Failure scenario: a real OCR bug or version mismatch in `predict()` is hidden, making diagnosis harder and potentially masking partial failures.
- User impact: misleading error information and harder debugging.
- Academic impact: runtime-comparison experiments across PaddleOCR versions become ambiguous.
- Recommended future ticket: `OCR-002: Log or classify predict-path exceptions explicitly`

### `OCR-001-F013`

- Severity: `Medium`
- Category: `Internal path exposure`
- Exact file: `api.py`
- Exact function or code area: `JSONResponse` payload construction (`api.py:233-257`)
- Status: `Confirmed fact`
- Description: the API response includes `"file_path": str(saved_file_path)`, exposing the server-side upload path.
- Failure scenario: clients learn internal filesystem layout and can correlate retained uploads with server paths.
- User impact: avoidable privacy and operational-information exposure.
- Academic impact: deployment hardening work is delayed because the API contract exposes internals.
- Recommended future ticket: `OCR-002: Remove internal filesystem paths from external responses`

### `OCR-001-F014`

- Severity: `Medium`
- Category: `Upload validation`
- Exact file: `api.py`
- Exact function or code area: extension checking and upload handling (`api.py:182-201`)
- Status: `Confirmed fact`
- Description: the API validates uploads only by filename extension and does not enforce MIME checks, file-signature checks, or file-size limits.
- Failure scenario: a mislabeled or very large file can reach disk and pipeline code before failing deeper in the stack.
- User impact: less predictable error behavior and possible resource exhaustion.
- Academic impact: robustness testing is incomplete because input validation is weak.
- Recommended future ticket: `OCR-002: Add MIME, signature, and size validation for uploads`

### `OCR-001-F015`

- Severity: `Medium`
- Category: `PHI leakage to logs`
- Exact file: `ocr/paddle_engine.py`, `pipeline.py`
- Exact function or code area: token printing (`ocr/paddle_engine.py:120-121`), row preview printing (`pipeline.py:161-166`)
- Status: `Confirmed fact`
- Description: OCR tokens and extracted row contents are printed directly to stdout.
- Failure scenario: application logs capture patient names, report metadata, and extracted medical values.
- User impact: privacy risk in shared terminals, server logs, or CI logs.
- Academic impact: benchmark logs may accidentally contain patient-like data and become non-shareable.
- Recommended future ticket: `OCR-002: Introduce structured debug logging with redaction controls`

### `OCR-001-F016`

- Severity: `Medium`
- Category: `Repository hygiene`
- Exact file: repository root and tracked generated artifacts
- Exact function or code area: no root `.gitignore`; tracked outputs under `table_row_building_output1/`
- Status: `Confirmed fact`
- Description: generated OCR outputs are tracked in Git, while caches such as `__pycache__` are untracked noise. The repository has no root-level `.gitignore`.
- Failure scenario: generated artifacts and stale outputs can be mistaken for canonical results or leak into future commits.
- User impact: confusing repository state and accidental data retention.
- Academic impact: experiment provenance is blurred by committed generated output.
- Recommended future ticket: `OCR-002: Separate source from generated artifacts and add repository hygiene rules`

### `OCR-001-F017`

- Severity: `Medium`
- Category: `Confidence propagation`
- Exact file: `api.py`, `adapters/kbs_adapter.py`
- Exact function or code area: row trimming in `api.py:207-216`, confidence access in `adapters/kbs_adapter.py:121-130`
- Status: `Confirmed fact`
- Description: pipeline rows expose `avg_confidence`, but the API rebuilds rows using `ocr_confidence = row.get("ocr_confidence")`, which is absent. The adapter then reads `ocr_confidence` or `confidence`, so confidence is effectively lost.
- Failure scenario: clients and KBS mapping metadata see `None` even when OCR confidence existed in pipeline output.
- User impact: confidence-aware triage or review is impossible through the API contract.
- Academic impact: downstream calibration studies cannot use row confidence reliably.
- Recommended future ticket: `OCR-002: Preserve and expose row confidence consistently from pipeline to API`

### `OCR-001-F018`

- Severity: `Medium`
- Category: `KBS semantic loss`
- Exact file: `adapters/kbs_adapter.py`
- Exact function or code area: `parse_number()` (`adapters/kbs_adapter.py:11-32`), `rows_to_kbs_payload()` (`adapters/kbs_adapter.py:86-163`)
- Status: `Confirmed fact`
- Description: the API-side adapter only maps rows whose results can be parsed as numeric values. Qualitative values such as `Positive`, `Negative`, or `Trace` are not represented in `patient_values`. Duplicate test IDs also overwrite earlier rows because `patient_values[test_id] = ...`.
- Failure scenario: a clinically meaningful qualitative test is returned by OCR but dropped from the KBS payload, or repeated analytes silently overwrite each other.
- User impact: incomplete downstream medical payloads.
- Academic impact: semantic-evaluation metrics for end-to-end extraction into the expert system would be biased.
- Recommended future ticket: `OCR-002: Expand KBS payload modeling to support qualitative and repeated results`

### `OCR-001-F019`

- Severity: `Medium`
- Category: `Test coverage / baseline absence`
- Exact file: whole repository
- Exact function or code area: no tests directory, no test config, no dataset, no ground truth
- Status: `Confirmed fact`
- Description: no automated unit tests, integration tests, API tests, Arabic/RTL tests, PDF tests, or regression datasets were found.
- Failure scenario: code changes cannot be validated automatically against known expected behavior.
- User impact: future fixes will rely on ad hoc manual inspection.
- Academic impact: there is no baseline, no reproducible benchmark, and no measurable regression guardrail.
- Recommended future ticket: `OCR-002: Establish baseline fixtures, golden outputs, and automated tests`

### `OCR-001-F020`

- Severity: `Medium`
- Category: `Shared OCR engine thread safety`
- Exact file: `api.py`
- Exact function or code area: `OCR_ENGINE = create_paddle_engine(BASE_SETTINGS)` (`api.py:62-63`)
- Status: `Hypothesis`
- Description: the API reuses one module-level OCR engine instance across requests without any lock or worker-isolation strategy.
- Failure scenario: if PaddleOCR internals are not thread-safe, concurrent requests may interfere or crash.
- User impact: unstable concurrent API behavior under load.
- Academic impact: performance and concurrency measurements remain uncertain until this is tested manually.
- Recommended future ticket: `OCR-002: Validate OCR engine concurrency behavior and choose an explicit serving model`
