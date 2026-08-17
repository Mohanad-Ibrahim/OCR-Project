# Medical Laboratory OCR API

## 1. Project Title

Medical Laboratory OCR API is a Python 3.11 project for extracting structured laboratory-test rows from image and PDF reports.

Supported FastAPI entry point:

```text
api.app:app
```

The legacy root `api.py` file is not the supported integration entry point.

## 2. Current Status

Completed:

- Image OCR pipeline.
- PDF processing.
- Native-text PDF extraction.
- Scanned-PDF OCR through rasterization.
- Multi-page PDF processing.
- Automatic public Arabic/English handling.
- Mixed Arabic/English support through the current single cached Arabic-capable recognizer path plus existing Unicode/Latin unit handling.
- Medical-test normalization.
- English and Arabic aliases in the medical registry.
- Unit normalization.
- Result, unit, reference-range, and flag validation.
- Confidence calibration.
- Row, page, and document quality scoring.
- Review prioritization.
- FastAPI API with Swagger, ReDoc, and deterministic OpenAPI artifact.
- Response profiles: `report`, `full`, `compact`, `integration`.
- API resource/security limits.
- Intermediate-image cleanup.
- GitHub-readiness checks.

Not included:

- Medical diagnosis, disease prediction, clinical approval, or treatment recommendations.
- Expert-system/KBS decisions as the supported API path.
- Frontend, accounts, database, authentication, queues, cloud deployment, Docker, or permanent uploaded-file storage.
- Medical certification.

## 3. Purpose

The project converts lab report images and PDFs into structured JSON for downstream review and integration. The API extracts rows, normalizes known test names and units, validates fields, attaches review signals, and returns a compact ordered report.

The output must be reviewed before clinical or operational use.

## 4. Supported Scope

This repository supports OCR extraction, PDF ingestion, normalization, validation, quality scoring, response shaping, and developer/runtime validation tools.

## 5. Unsupported Scope

This repository does not store patient records, authenticate users, run background jobs, deploy infrastructure, or make clinical decisions.

## 6. Supported Input Files

Supported extensions:

- `.png`
- `.jpg`
- `.jpeg`
- `.pdf`

Supported MIME types from `api/config.py`:

- `image/png`
- `image/jpeg`
- `application/pdf`
- `application/octet-stream`

The API validates file signatures. Mismatched extension/content, empty files, malformed PDFs, encrypted PDFs, oversized images, and oversized PDFs are rejected with stable error codes.

## 7. Automatic Arabic and English Processing

`POST /api/v1/ocr/analyze` no longer exposes a public `language` field. The API sets internal `language=auto`.

The endpoint is also report-category agnostic: it does not accept `test_category` or another report-category field. Integrators retain category selection in their own application data and send only the report file plus the documented optional OCR controls.

Current implementation:

- Native-text PDFs may avoid OCR entirely.
- Image/scanned PDF OCR uses a lazy cached model provider.
- `auto` maps to the Arabic recognizer configuration (`paddle_lang="ar"`) because that path is Arabic-capable and preserves Latin digits/units in the current pipeline.
- The pipeline does not run two complete OCR pipelines per request.
- Region-level script routing is not implemented.

## 8. Main Features

- FastAPI service with Swagger/ReDoc.
- Request IDs and structured error envelopes.
- Upload, image, PDF, timeout, and concurrency limits.
- Lazy cached OCR model provider.
- In-memory preprocessing stages by default.
- Temporary OCR working images cleaned after use.
- Native PDF text extraction.
- Scanned PDF raster OCR.
- Medical registry normalization.
- Field validation and review reasons.
- Default ordered report response.
- Explicit full/debug response.
- Git readiness checker.
- Fine rotational deskew with geometric acceptance rules and an OCR zero-token fallback (`OCR_FINE_DESKEW_*`).
- Perspective correction (page-quadrilateral, table-quadrilateral, and feature-flagged UVDoc fallback) with trial-OCR candidate safety before a corrected image is kept (`OCR_PERSPECTIVE_*`).
- Anchor-based row-to-field alignment with adaptive row bands and one-row-shift rejection to prevent misaligned results, units, and reference ranges.

## 9. Architecture Overview

Major layers:

- API layer: `api/`, request validation, response envelopes, runtime limits.
- OCR pipeline: `pipeline.py`, document loading, row reconstruction, validation, quality.
- Image preprocessing: `preprocessing.py`, in-memory transforms and one temporary OCR working image.
- PDF ingestion: `input/pdf_loader.py`, validation, classification, native extraction, rasterization.
- OCR provider/cache: `ocr/model_provider.py`, lazy process-memory model reuse.
- OCR wrapper: `ocr/paddle_engine.py`, PaddleOCR construction and output parsing.
- Medical registry: `medical_registry/tests.v1.json` and `medical_registry/loader.py`.
- Row reconstruction: `layout/`.
- Field validation and unit normalization: `postprocessing/`.
- Quality scoring: `quality/`.
- Response mapping: `api/report_mapper.py`, `api/response_mapper.py`, `api/response_profiles.py`.
- Runtime packs: `runtime_pdf_test_pack/`, `runtime_api_test_pack/`.

## 10. End-to-End Processing Flow

```text
Upload
-> API validation
-> temporary workspace
-> file-type detection
-> image or PDF ingestion
-> native PDF extraction or raster OCR
-> preprocessing
-> perspective correction (optional, feature-flagged)
-> fine rotational deskew (optional, feature-flagged)
-> OCR recognition
-> line reconstruction
-> table-row reconstruction
-> anchor-based row-to-field alignment
-> medical normalization
-> field validation
-> confidence and quality scoring
-> ordered report mapping
-> selected response profile
-> API response
-> temporary cleanup
```

## 11. Repository Structure

| Path | Purpose | Modify? | Risk |
| --- | --- | --- | --- |
| `api/` | Supported FastAPI application, routes, schemas, errors, runtime guards | Yes for API changes | Medium |
| `api/app.py` | Supported app object: `api.app:app` | Rarely | Medium |
| `api/report_mapper.py` | API-004 ordered report mapping | Yes for report contract changes | High |
| `api/response_mapper.py` | Full/debug canonical response mapping | Yes for full profile changes | Medium |
| `api/response_profiles.py` | Built-in profile loading/validation | Yes for new profiles | Medium |
| `config/` | OCR settings, aliases, response profile JSON | Yes carefully | Medium |
| `config/api_response_profiles/` | Built-in profile JSON files | Yes | Low/Medium |
| `medical_registry/` | Stable medical tests and aliases | Yes carefully | Medium |
| `postprocessing/` | Normalization, unit mapping, field validation | Yes carefully | High |
| `quality/` | Confidence, quality, review queue | Rarely | High |
| `input/` | File/PDF loading and validation | Rarely | High |
| `layout/` | Lines, headers, rows, RTL/multi-row logic | Rarely | High |
| `exporters/` | JSON/HTML exporters for CLI/manual flows | Yes | Low/Medium |
| `scripts/` | Validation, smoke, OpenAPI, manual baseline, Git readiness | Yes | Low/Medium |
| `tests/` | Deterministic unit tests | Yes | Low |
| `docs/` | Supporting docs and implementation reports | Yes | Low |
| `artifacts/openapi.json` | Committed OpenAPI artifact | Regenerate only | Low |
| `runtime_pdf_test_pack/` | Manual PDF runtime generator/runner | Yes | Medium |
| `runtime_api_test_pack/` | Manual API runtime runner | Yes | Medium |
| `pipeline.py` | Core OCR orchestration | Avoid casual edits | High |
| `preprocessing.py` | Image preprocessing transforms | Avoid casual edits | High |
| `fine_deskew.py` | Fine rotational deskew estimation, correction, artifacts | Avoid casual edits | High |
| `perspective.py` | Perspective correction (quadrilateral detection, UVDoc fallback), artifacts | Avoid casual edits | High |
| `layout/anchored_rows.py` | Anchor-based row-to-field alignment and calibration safety | Avoid casual edits | High |
| `requirements.txt` | Runtime dependencies | Review carefully | Medium |
| `requirements-dev.txt` | Test dependencies | Review carefully | Low |
| `.env.example` | Safe environment template | Yes | Low |
| `.gitignore` | GitHub artifact policy | Yes | Low |
| `api.py` | Legacy root API | Do not use for new integration | High |

## 12. Requirements

Runtime dependencies from `requirements.txt`:

```text
numpy
opencv-python
paddleocr
paddlepaddle
fastapi
uvicorn
python-multipart
```

Development dependency from `requirements-dev.txt`:

```text
pytest>=8,<9
```

Additional imports used by the code come from installed packages or transitive dependencies, including `pymupdf`/`fitz`, `pydantic`, `starlette`, `httpx` for TestClient paths, and Pillow for runtime PDF pack generation.

## 13. Python Environment Setup

Use Python 3.11.

Windows Conda example:

```powershell
conda create -n env311 python=3.11
conda activate env311
python --version
python -m pip install --upgrade pip
python -m pip install -r requirements.txt
python -m pip install -r requirements-dev.txt
```

Machine-specific example path used in local validation:

```text
C:\Users\Mohanad\.conda\envs\env311\python.exe
```

Another developer will have a different path.

## 14. Installing Dependencies

Normal install source:

```powershell
python -m pip install -r requirements.txt
python -m pip install -r requirements-dev.txt
```

Verify critical imports:

```powershell
python -c "import fastapi, uvicorn, cv2, numpy, paddleocr; import fitz; print('imports ok')"
```

Do not install conflicting CPU/GPU Paddle packages at the same time unless Paddle's official compatibility guidance says it is valid for your environment.

## 15. CPU Installation and Operation

The supported API path reads `OCR_DEVICE` and falls back to `cpu` when the variable is unset.

CPU verification:

```powershell
python -c "import paddle; print('Version:', paddle.__version__); print('CUDA compiled:', paddle.is_compiled_with_cuda()); print('Device:', paddle.get_device())"
```

Expected CPU-only result:

- `paddle.is_compiled_with_cuda()` is `False`.
- `paddle.get_device()` contains `cpu`.

Recommended CPU operation:

- Keep `API_MAX_CONCURRENT_OCR_REQUESTS=1`.
- Expect the first scanned image/PDF request to be slower because the OCR model initializes lazily.
- Increase timeout only after measuring local runtime.

## 16. GPU Installation and Operation

Low-level OCR construction supports device selection through `AppSettings.device`. `ocr/paddle_engine.py` prepares the Windows CUDA DLL directory before importing PaddleOCR, normalizes `gpu` to `gpu:0`, and retains compatibility with older PaddleOCR constructor signatures.

API device configuration:

- Set `OCR_DEVICE=gpu:0` before starting Uvicorn to use NVIDIA GPU device 0.
- If `OCR_DEVICE` is unset or empty, the supported FastAPI path falls back to `cpu`.
- On Windows, CUDA 13 DLLs are resolved from the active environment before Paddle/PaddleOCR is imported.

CLI path:

```powershell
python main.py --device gpu --lang ar
```

This path is interactive and legacy/manual, not the supported API integration path.

## 17. Switching from CPU to GPU

Use this process before changing project code:

1. Confirm an NVIDIA GPU exists:

```powershell
nvidia-smi
```

2. Check the active Python environment:

```powershell
python --version
python -c "import paddle; print(paddle.__version__)"
```

3. Select the matching official PaddlePaddle GPU package for your OS, Python version, Paddle version, CUDA, and driver.

4. If required by the official Paddle instructions, remove the CPU build first:

```powershell
python -m pip uninstall paddlepaddle
python -m pip install <matching-paddlepaddle-gpu-package-from-official-paddle-install-selector>
```

5. Verify CUDA build:

```powershell
python -c "import paddle; print(paddle.__version__); print(paddle.is_compiled_with_cuda()); print(paddle.get_device())"
```

6. Verify explicit device selection without initializing PaddleOCR:

```powershell
python -c "import paddle; paddle.set_device('gpu:0'); print(paddle.get_device()); x=paddle.to_tensor([1.0]); print(float(x.numpy()[0]))"
```

7. To use GPU in the supported API, set the process environment before startup: `$env:OCR_DEVICE='gpu:0'`.

8. Restart the API after changing device configuration.

9. Trigger one small scanned OCR request.

10. Watch runtime logs and GPU memory.

11. Keep concurrency low first. GPU out-of-memory failures are more likely with concurrent OCR.

12. To return the API to CPU, set `OCR_DEVICE=cpu` (or unset it) and restart Uvicorn.

Do not use a universal GPU install command. Paddle GPU wheels depend on CUDA/driver/Python/Paddle compatibility.

## 18. Verifying the Active Paddle Device

Paddle-only checks, no PaddleOCR initialization:

```powershell
nvidia-smi
python -c "import paddle; print('Version:', paddle.__version__); print('CUDA:', paddle.is_compiled_with_cuda()); print('Device:', paddle.get_device())"
python -c "import paddle; paddle.set_device('gpu:0'); print('Selected:', paddle.get_device())"
```

Common interpretations:

- GPU exists but `is_compiled_with_cuda()` is `False`: CPU Paddle package is installed.
- `paddle.set_device('gpu:0')` fails: CUDA build, driver, or visible-device issue.
- `gpu:1` fails: second GPU is not visible or does not exist.
- First OCR request crashes: likely CUDA/PaddleOCR compatibility or GPU memory issue.

Local audit note: the currently active interpreter reported Paddle `3.3.0`, CUDA compiled `True`, and `gpu:0`. That reflects this machine only, not a repository requirement.

## 19. OCR Model Initialization and Caching

`ocr/model_provider.py` provides lazy, thread-safe, process-memory OCR model caching.

Behavior:

- No OCR model initializes when importing `api.app:app`.
- `/health`, readiness, Swagger, and OpenAPI generation do not initialize OCR.
- Native-text PDFs can avoid OCR initialization.
- First OCR-required request may initialize the model.
- Model objects are reused across API requests in the same process.
- Restarting the API recreates in-memory model objects.
- PaddleOCR may maintain disk model caches outside the repository.

Readiness states:

- `unavailable`
- `available_not_initialized`
- `initialized`

## 20. Environment Variables

Variables from `.env.example` and API config:

| Name | Type | Default | Allowed values | Purpose | Restart | Risk |
| --- | --- | --- | --- | --- | --- | --- |
| `API_HOST` | string | `0.0.0.0` | host/IP | Config default host | Yes | Low |
| `API_PORT` | int | `8000` | positive port | Config default port | Yes | Low |
| `OCR_DEVICE` | string | `cpu` | `cpu`, `gpu:0`, ... | PaddleOCR device selection | Yes | High |
| `INTERNAL_OCR_API_KEY` | string | empty | shared secret or empty | Requires `X-Internal-OCR-Key` on `/api/v1/ocr/*` when set | Yes | Medium |
| `API_MAX_UPLOAD_BYTES` | int | `20971520` | positive bytes | Upload cap | Yes | Medium |
| `API_MAX_PDF_PAGES` | int | `25` | positive count | PDF page cap | Yes | Medium |
| `API_REQUEST_TIMEOUT_SECONDS` | float | `120` | positive seconds | OCR wait timeout | Yes | Medium |
| `API_MAX_CONCURRENT_OCR_REQUESTS` | int | `1` | positive count | Concurrent OCR slots | Yes | High |
| `API_MAX_FILENAME_CHARS` | int | `180` | positive count | Filename length cap | Yes | Low |
| `API_MAX_MULTIPART_FIELD_CHARS` | int | `64` | positive count | Small form field cap | Yes | Low |
| `API_MAX_IMAGE_PIXELS` | int | `20000000` | positive pixels | Decoded image limit | Yes | Medium |
| `API_PDF_RENDER_DPI` | int | `200` | positive DPI | Scanned PDF render DPI | Yes | High |
| `API_PDF_MAX_RENDERED_WIDTH` | int | `2200` | positive pixels | Per-page render width | Yes | Medium |
| `API_PDF_MAX_RENDERED_HEIGHT` | int | `3000` | positive pixels | Per-page render height | Yes | Medium |
| `API_PDF_MAX_RENDERED_PIXELS` | int | `4500000` | positive pixels | Per-page render pixels | Yes | High |
| `API_PDF_MAX_TOTAL_RENDERED_PIXELS` | int | `30000000` | positive pixels | Total render pixels | Yes | High |
| `API_TEMP_ROOT` | path | empty | writable path or empty | Request temp root | Yes | Medium |
| `API_CORS_ORIGINS` | CSV URLs | localhost origins | explicit http/https URLs | Browser CORS allowlist | Yes | Medium |
| `SAVE_DEBUG_IMAGES` | bool | `false` | `true`, `false` | Local debug images | Yes | Low |
| `OCR_LAYOUT_DEBUG_ENABLED` | bool | `false` | `true`, `false` | Save layout debug artifacts per request | Yes | Low |
| `OCR_LAYOUT_DEBUG_DIR` | path | `artifacts/ocr_layout_debug` | writable path | Layout debug artifact root | Yes | Low |
| `OCR_FINE_DESKEW_ENABLED` | bool | `false` | `true`, `false` | Enable fine rotational deskew | Yes | Medium |
| `OCR_FINE_DESKEW_MIN_ANGLE` | float | `0.30` | degrees | Below this, treated as already straight | Yes | Low |
| `OCR_FINE_DESKEW_MAX_ANGLE` | float | `15.0` | degrees | Above this, rejected as out of range | Yes | Medium |
| `OCR_FINE_DESKEW_MIN_LINES` | int | `3` | positive count | Minimum accepted horizontal lines to estimate an angle | Yes | Medium |
| `OCR_FINE_DESKEW_MIN_ABSOLUTE_IMPROVEMENT` | float | `0.50` | degrees | Minimum absolute residual improvement to accept a correction | Yes | Medium |
| `OCR_FINE_DESKEW_MIN_RELATIVE_IMPROVEMENT` | float | `0.30` | ratio | Minimum relative residual improvement to accept a correction | Yes | Medium |
| `OCR_FINE_DESKEW_TARGET_RESIDUAL` | float | `0.75` | degrees | Residual angle considered acceptable on its own | Yes | Medium |
| `OCR_FINE_DESKEW_SAVE_IMAGES` | bool | `false` | `true`, `false` | Save fine-deskew debug artifacts per request | Yes | Low |
| `OCR_FINE_DESKEW_OUTPUT_DIR` | path | `artifacts/ocr_fine_deskew` | writable path | Fine-deskew artifact root | Yes | Low |
| `OCR_PERSPECTIVE_ENABLED` | bool | `false` | `true`, `false` | Enable perspective correction | Yes | Medium |
| `OCR_PERSPECTIVE_USE_UVDOC` | bool | `false` | `true`, `false` | Allow the UVDoc fallback when no reliable quadrilateral is found | Yes | Medium |
| `OCR_PERSPECTIVE_SAVE_IMAGES` | bool | `false` | `true`, `false` | Save perspective-correction debug artifacts per request | Yes | Low |
| `OCR_PERSPECTIVE_OUTPUT_DIR` | path | `artifacts/ocr_perspective` | writable path | Perspective-correction artifact root | Yes | Low |

## 21. Running the API

Run from repository root:

```powershell
python -m uvicorn api.app:app --host 127.0.0.1 --port 8000
```

Windows explicit interpreter example:

```powershell
C:\Users\Mohanad\.conda\envs\env311\python.exe -m uvicorn api.app:app --host 127.0.0.1 --port 8000
```

Stop with `Ctrl+C`.

Change port:

```powershell
python -m uvicorn api.app:app --host 127.0.0.1 --port 8001
```

Expose on LAN carefully:

```powershell
python -m uvicorn api.app:app --host 0.0.0.0 --port 8000
```

Use `api.app:app`, not root `api.py`.

## 22. Swagger, ReDoc, and OpenAPI

URLs after startup:

```text
http://127.0.0.1:8000/docs
http://127.0.0.1:8000/redoc
http://127.0.0.1:8000/openapi.json
```

Swagger steps:

1. Open `/docs`.
2. Expand `POST /api/v1/ocr/analyze`.
3. Upload a PDF/PNG/JPG/JPEG.
4. Do not provide a language field.
5. Choose `response_profile`: `report`, `full`, `compact`, or `integration`.
6. Optionally choose `preprocessing_step`.
7. Execute.
8. Inspect `X-Request-ID`, `success`, `report.status`, `report.tests`, `report.needs_review`, and `error` if present.

OpenAPI artifact:

```powershell
python scripts\export_openapi.py
python scripts\export_openapi.py --check
```

## 23. API Endpoints

| Method | Route | Purpose |
| --- | --- | --- |
| `GET` | `/health` | Liveness |
| `GET` | `/api/v1/health/ready` | Readiness and dependency status |
| `GET` | `/api/v1/info` | Capabilities and limits |
| `GET` | `/api/v1/response-profiles` | List built-in profiles |
| `GET` | `/api/v1/response-profiles/{profile_name}` | Safe profile summary |
| `POST` | `/api/v1/ocr/analyze` | Analyze one lab report image/PDF |

## 24. Analyze Request

Multipart form fields:

| Field | Type | Required | Default | Allowed values |
| --- | --- | --- | --- | --- |
| `file` | file | yes | none | PDF, PNG, JPG, JPEG |
| `preprocessing_step` | string | no | `enhanced` | `original`, `resized_color`, `gray`, `shadow_removed`, `contrast_enhanced`, `adaptive_threshold`, `otsu_threshold`, `sharpened`, `enhanced`, `auto` |
| `continue_on_page_error` | bool | no | `true` | `true`, `false` |
| `include_diagnostics` | bool | no | `false` | `true`, `false` |
| `response_profile` | string | no | `report` | `report`, `full`, `compact`, `integration` |

There is no public `language` field.

## 25. Default Report Response

Default success envelope:

```json
{
  "success": true,
  "request_id": "ocr-example",
  "api_version": "1.0.0",
  "response_contract_version": "2.0",
  "response_profile": {"name": "report", "version": "1.0"},
  "report": {
    "status": "success",
    "document_type": "image",
    "original_filename": "report.png",
    "pages_count": 1,
    "tests_count": 1,
    "needs_review": false,
    "review_count": 0,
    "tests": [
      {
        "order": 1,
        "row_id": "page-0001-row-0001",
        "page": 1,
        "test_code": "CBC_HGB",
        "name": "Hemoglobin",
        "original_name": "Hemoglobin",
        "value": 13.5,
        "value_raw": "13.5",
        "unit": "g/dL",
        "reference_range": {"raw": "13.0 - 17.0", "min": 13.0, "max": 17.0, "operator": null},
        "flag": null,
        "needs_review": false,
        "review_reasons": []
      }
    ]
  },
  "error": null
}
```

Test field meanings:

| Field | Meaning |
| --- | --- |
| `order` | Deterministic report order |
| `row_id` | Stable row provenance ID |
| `page` | 1-based source page |
| `test_code` | Registry code or null |
| `name` | Canonical normalized test name |
| `original_name` | Extracted test name text |
| `value` | Parsed number/string, or null |
| `value_raw` | Raw extracted value |
| `unit` | Normalized unit or raw plausible unit |
| `reference_range` | Object with `raw`, `min`, `max`, `operator` |
| `flag` | Normalized flag or null |
| `needs_review` | Row-level review signal |
| `review_reasons` | Stable reason codes |

The default report does not include OCR token arrays, bounding boxes, source paths, page images, or full diagnostic evidence.

## 26. Detailed/Full Response

Request explicit debug output:

```text
response_profile=full
```

`full` returns detailed data under `data`, including document metadata, quality summary, pages, tests, review queue, warnings, and diagnostics when `include_diagnostics=true`.

Use `full` for debugging and manual review, not normal backend integration.

## 27. Editing the Response Shape

Actual flow:

```text
Internal OCR result
-> canonical public response or report mapper
-> response profile/report envelope
-> API response
```

Files:

- `api/report_mapper.py`: default `report`, `compact`, and `integration` ordered report shape.
- `api/response_mapper.py`: detailed `full` response mapping and profile projection.
- `api/response_profiles.py`: profile validation, built-in list, summaries.
- `config/api_response_profiles/*.json`: profile metadata and full/debug projection config.

Configuration-only changes can select full-profile fields, aliases, null omission, empty omission, diagnostics permission, and flatten behavior.

Code changes are required for envelope shape, nested report structure, value parsing, reference-range structure, or new calculated fields.

## 28. Creating a New Response Profile

Profiles are not auto-discovered. They are fixed by `BUILTIN_PROFILE_NAMES` in `api/response_profiles.py`.

Process:

1. Copy the closest JSON file in `config/api_response_profiles/`.
2. Rename it.
3. Update `profile.name`, `description`, and `response_contract_version`.
4. Use only allowlisted top-level sections, test fields, and page fields.
5. Add safe shallow aliases if needed.
6. Add the new name to `BUILTIN_PROFILE_NAMES`.
7. Update tests.
8. Run profile tests.
9. Regenerate/check OpenAPI.
10. Restart the API.
11. Verify `/api/v1/response-profiles`.
12. Test `/api/v1/ocr/analyze`.

Validation rejects unknown fields, duplicate fields, unsafe aliases, alias collisions, unsupported profile versions, and unsupported contract versions.

## 29. Adding Medical Tests

Registry file:

```text
medical_registry/tests.v1.json
```

Required schema fields:

```json
{
  "test_code": "CBC_HGB",
  "canonical_name": "Hemoglobin",
  "category": "CBC",
  "aliases": ["HGB", "HB", "Hemoglobin"],
  "compact_aliases": ["HGB"],
  "expected_unit_families": ["mass_concentration"],
  "result_kind": "numeric",
  "context_rules": {},
  "notes": "",
  "enabled": true
}
```

Procedure:

1. Choose a stable unique `test_code`.
2. Choose a canonical English `canonical_name`.
3. Add English and Arabic aliases.
4. Preserve logical Arabic Unicode.
5. Do not manually reverse Arabic text.
6. Avoid vague aliases that collide.
7. Use `context_rules` only when needed for disambiguation.
8. Validate the registry.
9. Add or update a focused normalization test.
10. Run the full suite.

Validation:

```powershell
python scripts\validate_medical_registry.py
```

## 30. Adding Arabic and English Aliases

Add aliases to the relevant registry test entry:

```json
"aliases": ["Fasting Blood Sugar", "FBS", "FBG", "<logical Arabic alias>"]
```

Rules:

- Keep aliases specific.
- Avoid assigning one alias to multiple enabled tests.
- Do not add punctuation-only aliases.
- Use `compact_aliases` for compact forms only when collision risk is understood.

The registry builds exact, normalized, compact, context, and fuzzy alias indexes.

## 31. Editing Unit Normalization

Primary unit map:

```text
postprocessing/dictionaries.py
```

Implementation:

```text
postprocessing/normalizers.py -> normalize_unit()
postprocessing/field_validation.py -> validate_unit()
```

Example:

```python
UNIT_DICTIONARY = {
    "mg/dL": ["mg/dl", "mg / dl", "mg%", "mg dl"]
}
```

Behavior:

- Known aliases normalize to canonical unit.
- Numeric-only units emit `numeric_only_unit` and `field_alignment_suspected`.
- Plausible unknown units can emit `unknown_unit`.
- Invalid unit text can require review.

Validation:

```powershell
python -m pytest tests\unit\test_ocr005_field_validation.py -q
python -m pytest tests\unit -q
```

## 32. Confidence, Quality, and Review

Field validation tracks source confidence where OCR provides it. Native PDF text can have `confidence: null`.

Review signals come from:

- Missing/unparseable results.
- Low or critically low OCR confidence.
- Malformed units/reference ranges.
- Field alignment warnings.
- Unresolved test names.
- Merged rows or ambiguous structures.

Default report exposes compact review state through `needs_review`, `review_count`, and per-test `review_reasons`. Full/debug response exposes richer quality and review queue details.

## 33. API Limits and Security

Implemented protections:

- Upload byte limit.
- Filename length limit.
- Multipart field length limit.
- File signature validation.
- Image decode and pixel limit.
- PDF validation, encryption/password rejection, page count limit.
- PDF render size and total rendered-pixel limits.
- OCR timeout.
- OCR concurrency guard.
- Isolated temporary request workspace.
- Request ID middleware.
- Privacy-safe structured logging.
- `Cache-Control: no-store` on OCR responses.
- `X-Content-Type-Options: nosniff`.
- `Referrer-Policy: no-referrer`.
- Explicit CORS origins.

Increasing CPU/GPU concurrency can increase memory pressure. Keep GPU concurrency low until measured.

## 34. Testing

Deterministic unit suite:

```powershell
python -m pytest tests\unit -q
```

Registry:

```powershell
python scripts\validate_medical_registry.py
```

OpenAPI:

```powershell
python scripts\export_openapi.py
python scripts\export_openapi.py --check
```

Runtime import/readiness:

```powershell
python scripts\check_api_runtime.py
```

Git readiness:

```powershell
python scripts\check_git_readiness.py
```

Focused tests:

- API-004: `tests\unit\test_api004_auto_bilingual_report.py`
- Cleanup: `tests\unit\test_cleanup001_git_readiness.py`
- Response profiles: `tests\unit\test_api002_response_profiles.py`
- API runtime QA: `tests\unit\test_api003_runtime_qa.py`
- Quality: `tests\unit\test_ocr009_quality_scoring.py`
- PDF orchestration: `tests\unit\test_ocr008_pdf_orchestration.py`

Unit tests should not initialize live PaddleOCR.

## 35. Runtime Verification Packs

PDF runtime pack:

```powershell
python runtime_pdf_test_pack\generate_pdf_test_pack.py
python runtime_pdf_test_pack\run_pdf_test_pack.py --continue-on-error
```

API runtime pack:

```powershell
python runtime_api_test_pack\run_api_runtime_pack.py
```

Notes:

- Runtime packs are manual checks.
- Generated inputs/outputs are ignored by Git.
- Scanned cases may initialize PaddleOCR.
- Run the API separately before the API runtime pack.
- Runtime packs do not replace the deterministic unit suite.

## 36. GitHub Preparation

Run:

```powershell
python scripts\check_git_readiness.py
git status --short
```

Ignored:

- Image files.
- Generated datasets.
- Runtime generated inputs/outputs.
- Local `.env`.
- Python caches.
- IDE files.
- Model caches.
- Debug images.

Kept intentionally:

- `artifacts/openapi.json`
- `.env.example`
- `config/**/*.json`
- `medical_registry/*.json`
- Source code, docs, and tests

If ignored artifacts were already tracked, `.gitignore` does not untrack them. Review carefully, then use:

```powershell
git rm -r --cached .
git add .
git status --short
```

Review staged files before committing.

## 37. Troubleshooting

| Symptom | Likely cause | Verify | Safe fix |
| --- | --- | --- | --- |
| Wrong Python | Environment mismatch | `python --version` | Activate Python 3.11 env |
| Missing FastAPI | Dependencies not installed | `python -c "import fastapi"` | Install requirements |
| Missing PaddleOCR | Runtime dependency missing | `python -c "import paddleocr"` | Install requirements |
| Paddle reports CPU after GPU install | CPU build installed or wrong env | Paddle device command | Install matching GPU build in active env |
| `is_compiled_with_cuda()` false | CPU Paddle package | Paddle device command | Use official matching GPU package |
| `nvidia-smi` missing | Driver/GPU unavailable | `nvidia-smi` | Fix driver/environment |
| GPU out of memory | Concurrency/input too high | Runtime logs, GPU memory | Lower concurrency/input size |
| Port 8000 busy | Existing process | Try `/health` or netstat | Use another port |
| Swagger unavailable | API not running/import error | Server logs | Fix startup error |
| Readiness degraded | Dependency/profile/registry issue | `/api/v1/health/ready` | Fix reported check |
| Request timeout | OCR too slow | Error code | Lower input size or increase timeout |
| Service busy | Concurrency slot full | Error code | Retry or raise limit carefully |
| CORS issue | Origin not allowed | Browser console | Update `API_CORS_ORIGINS` |
| Invalid response profile | Unknown name | Error details | Use built-in profile |
| First OCR request slow | Lazy model init | Logs | Wait; subsequent requests reuse model |
| Arabic OCR poor | Image/model/layout limitation | Full profile/manual review | Improve input or review rows |
| Mixed report issue | Current implementation is not region-routed | Full profile/manual review | Review flagged rows |
| Native Arabic PDF classified mixed | PDF text/glyph behavior | Page diagnostics | Use runtime PDF guide |
| Profile startup failure | Bad JSON/config | API logs/tests | Fix schema/aliases |
| Alias collision | Duplicate alias across tests | Registry validation | Rename/remove alias |
| Unknown unit remains reviewable | Unit not mapped | Field validation tests | Add unit alias carefully |
| OpenAPI stale | API changed without export | `export_openapi.py --check` | Regenerate artifact |
| Image file detected | Artifact in repo | `check_git_readiness.py` | Remove/ignore artifact |
| `.env` detected | Secret/local config present | `check_git_readiness.py` | Remove from repo, keep `.env.example` |
| Ignored files still tracked | Git index retains files | `git status --short` | Review and re-apply `.gitignore` safely |

## 38. Safe Modification Matrix

| Goal | File(s) | Validation | Risk |
| --- | --- | --- | --- |
| Change API port | env/uvicorn command | `/health` | Low |
| Change CPU/GPU device | `api/services/ocr_service.py`, `config/settings.py` | Paddle checks, API runtime, focused OCR | High |
| Change concurrency | `API_MAX_CONCURRENT_OCR_REQUESTS` | API runtime tests | Medium/High |
| Change timeout | `API_REQUEST_TIMEOUT_SECONDS` | API runtime tests | Medium |
| Add medical alias | `medical_registry/tests.v1.json` | Registry + focused tests | Medium |
| Add medical test | `medical_registry/tests.v1.json` | Registry + full suite | Medium |
| Add unit alias | `postprocessing/dictionaries.py` | OCR-005 tests + full suite | Medium |
| Rename response field | `api/report_mapper.py` or full profile aliases | API tests + OpenAPI | High |
| Remove response field | `api/report_mapper.py` or profile JSON | API tests + OpenAPI | High |
| Add response profile | Profile JSON + `api/response_profiles.py` | API-002/API-004 + OpenAPI | Medium |
| Change report contract | `api/report_mapper.py`, schemas/docs | Full suite + integration review | High |
| Change confidence threshold | `postprocessing/field_validation.py`, `quality/` | OCR-005/OCR-009 + full suite | High |
| Change preprocessing | `preprocessing.py` | OCR/PDF/runtime validation | High |
| Change row reconstruction | `layout/` | OCR-004/006/007/008/009 + runtime | High |
| Change PDF ingestion | `input/pdf_loader.py` | OCR-008 + runtime PDF pack | High |
| Change OCR model | `ocr/` | Paddle checks + runtime OCR | High |

## 39. Legacy Files

`api.py` at repository root is legacy. It is retained for compatibility but is not the supported integration entry point.

Do not use:

```powershell
python api.py
```

Use:

```powershell
python -m uvicorn api.app:app --host 127.0.0.1 --port 8000
```

## 40. Final Integration Checklist

- Create Python 3.11 environment.
- Install `requirements.txt`.
- Install `requirements-dev.txt` for tests.
- Copy `.env.example` to local `.env` only if needed.
- Keep `SAVE_DEBUG_IMAGES=false`.
- Run registry validation.
- Run full unit suite.
- Run OpenAPI check.
- Run API runtime check.
- Run Git readiness check.
- Start `api.app:app`.
- Open Swagger.
- Upload image/PDF without `language`.
- Read `payload.report`.
- Route `needs_review` rows to human review.
- Use `response_profile=full` only for debugging.
- Do not use root `api.py` for new integrations.
- Review Git status before committing.

## 41. Medical Disclaimer

This service extracts structured laboratory data and provides confidence, quality, and review metadata. It does not provide medical diagnosis, treatment advice, clinical approval, emergency guidance, or medical certification. Human review is required before using extracted values in clinical or operational decisions.

## Supporting Documentation

- [CPU/GPU Configuration Guide](docs/CPU_GPU_CONFIGURATION_GUIDE.md)
- [Final Response Customization Guide](docs/FINAL_RESPONSE_CUSTOMIZATION_GUIDE.md)
- [Project Handoff Guide](docs/PROJECT_HANDOFF_GUIDE.md)
- [Developer Customization Guide](docs/DEVELOPER_CUSTOMIZATION_GUIDE.md)
- [Integration Checklist](docs/INTEGRATION_CHECKLIST.md)
- [API-003 Security and Limits](docs/API_003_SECURITY_AND_LIMITS.md)
- [OpenAPI Artifact](artifacts/openapi.json)
## Laravel Internal Integration Security

The OCR extraction endpoint supports an optional shared internal key. Set `INTERNAL_OCR_API_KEY` in the FastAPI process and set the same value as `OCR_SERVICE_API_KEY` in Laravel. When configured, `POST /api/v1/ocr/analyze` requires:

```http
X-Internal-OCR-Key: <secret>
```

The comparison is constant-time. The key is never returned by `/health`, `/api/v1/info`, logs, or error responses. Leaving the variable empty keeps this check disabled for local development. Production must use a private service network and a strong secret; do not expose this OCR service publicly without protection.

LabLearn local integration runs FastAPI separately on port `9001`:

```powershell
$env:OCR_DEVICE='gpu:0'
$env:INTERNAL_OCR_API_KEY=''
C:\Users\M3aZ\.conda\envs\ocr311\python.exe -m uvicorn api.app:app --host 127.0.0.1 --port 9001
```

The liveness response includes only safe service metadata: status, service name, API version, and configured CPU/GPU device.
