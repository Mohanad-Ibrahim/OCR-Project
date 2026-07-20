# API-003 Implementation Report

## Status

PASS.

## Files Created

- `api/runtime.py`
- `scripts/check_api_runtime.py`
- `scripts/run_api_smoke.py`
- `runtime_api_test_pack/README.md`
- `runtime_api_test_pack/run_api_runtime_pack.py`
- `tests/unit/test_api003_runtime_qa.py`
- `docs/API_003_SECURITY_AND_LIMITS.md`
- `docs/API_003_MANUAL_RUNTIME_GUIDE.md`
- `docs/API_003_IMPLEMENTATION_REPORT.md`

## Files Modified

- `api/app.py`
- `api/config.py`
- `api/errors.py`
- `api/middleware.py`
- `api/routes/health.py`
- `api/routes/ocr.py`
- `api/services/ocr_service.py`
- `scripts/export_openapi.py`
- `.env.example`
- `README.md`
- `artifacts/openapi.json`

## Runtime Audit Findings

The app startup path imports `api.app:app`, validates built-in response profiles, registers API routes, and does not initialize PaddleOCR. Native PDF inspection uses PyMuPDF and can proceed without PaddleOCR when pages are native text. Image, scanned PDF, and OCR-required mixed PDF paths require the OCR dependency.

Existing isolated temporary directories are retained. Request IDs and fixed response envelopes remain in place. Swagger examples now include API-003 limits and errors.

## Timeout Policy

`API_REQUEST_TIMEOUT_SECONDS` defaults to `120`. The analyze route wraps OCR processing with `asyncio.wait_for` and returns `request_timeout` with HTTP 504. Cancellation is cooperative; unsafe hard thread termination is not used.

## Concurrency Policy

`API_MAX_CONCURRENT_OCR_REQUESTS` defaults to `1`. A bounded async guard rejects excess OCR requests with `service_busy` and HTTP 503 before OCR initialization. Slots are released on success, failure, and timeout.

## Upload And Resource Protections

Upload byte streaming remains bounded by `API_MAX_UPLOAD_BYTES`. Filename length, form field length, image pixels, PDF page count, PDF render dimensions, per-page rendered pixels, and total rendered pixels are configurable.

## Image Protections

Images are signature-checked, decoded before OCR, rejected when invalid/truncated, and pixel-bounded before OCR starts. EXIF metadata is not exposed in API responses.

## PDF Protections

PDF signature, parseability, encryption/password state, page count, page dimensions, rendered pixels, and total rendered pixels are checked before OCR-required processing. Native-text extraction remains preferred.

## Readiness Behavior

Readiness reports configuration, PyMuPDF, PaddleOCR availability/initialization state, medical registry state, and response profile state without initializing OCR models.

## Logging And Privacy

Middleware logs concise request metadata only. It does not log raw OCR tokens, uploaded bytes, full extracted report text, patient identifiers, absolute temp paths, or stack traces in normal responses.

## Response Headers

Responses include `X-Request-ID`, `X-Processing-Time-Ms`, `X-Content-Type-Options: nosniff`, and `Referrer-Policy: no-referrer`. OCR responses also include `Cache-Control: no-store`.

## CORS QA

Default origins are explicit localhost development origins. Wildcards and malformed origins are rejected by configuration validation. Credentials remain disabled and request/duration headers are exposed.

## Swagger And OpenAPI Changes

Swagger documents response profiles, diagnostics behavior, resource limits, timeout, concurrency, native/scanned PDF behavior, Arabic support, quality/review semantics, and standardized errors. `scripts/export_openapi.py --check` verifies deterministic artifact freshness.

## Runtime Smoke Scripts

`scripts/check_api_runtime.py` verifies import, OpenAPI generation, lazy OCR initialization, required routes, default profile, profile loading, and `.env.example` coverage.

`scripts/run_api_smoke.py` targets a running API and checks health, readiness, info, profile listing, and optional analyze upload without printing full medical text.

## Runtime API Pack

`runtime_api_test_pack/run_api_runtime_pack.py` targets a running API, reuses existing PDF fixtures, writes compact structural summaries by default, and preserves request IDs.

## Validation

Commands:

```powershell
python -m pytest tests\unit\test_api003_runtime_qa.py -q
python -m pytest tests\unit -q
python scripts\validate_medical_registry.py
python scripts\export_openapi.py
python scripts\export_openapi.py --check
python scripts\check_api_runtime.py
python -m py_compile api\runtime.py api\config.py api\errors.py api\middleware.py api\routes\health.py api\routes\ocr.py api\services\ocr_service.py scripts\export_openapi.py scripts\check_api_runtime.py scripts\run_api_smoke.py runtime_api_test_pack\run_api_runtime_pack.py tests\unit\test_api003_runtime_qa.py
```

Results:

- Focused API-003 tests: 13 passed.
- API-001/API-002/API-003 focused regression: 65 passed.
- Full deterministic unit suite: 445 passed.
- Medical registry validation: passed (`enabled_test_count: 40`, `alias_count: 273`, `compact_alias_count: 255`, `conflicts: none`).
- OpenAPI export: passed and regenerated `artifacts/openapi.json`.
- OpenAPI check: passed (`artifacts/openapi.json` is current).
- Runtime import check: passed.
- Python syntax validation: passed for changed Python files.

## Tests Not Performed

Codex did not start a long-running API server, run live PaddleOCR intentionally, run `runtime_api_test_pack`, run `runtime_pdf_test_pack`, run broad OCR benchmarking, or run the 272-file dataset.

During an initial failed API-003 test draft, a malformed null-byte filename case passed through the multipart parser and reached the cached PaddleOCR path. The test was corrected to validate the service-layer null-byte guard directly, and final validation does not use that OCR path.

## Runtime API Status

Import, route, OpenAPI, and TestClient runtime boundaries are validated. Manual Swagger/runtime-pack execution is documented for a separately started API server.

## Backward Compatibility

API-001 and API-002 public behavior remains compatible. The default profile remains `full`.

## Known Limitations

Timeout cancellation is cooperative. CPU-bound OCR library calls may continue briefly after HTTP timeout if the underlying library does not yield. API-003 does not add authentication, database, frontend, diagnosis, KBS, queues, cloud storage, Docker, or deployment infrastructure.

## Unchanged Components

OCR logic, OCR model, preprocessing, PDF orchestration, quality scoring, medical registry, response profiles, diagnosis, KBS, frontend, database, authentication, queues, and deployment were unchanged.

## Recommended HANDOFF-001 Scope Only

HANDOFF-001 should complete README, Docker runtime, integration package, and final handoff checklist.
