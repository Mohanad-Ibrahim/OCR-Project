# API-002 Implementation Report

## Status

PASS.

## Files Created

- `api/response_profiles.py`
- `api/routes/profiles.py`
- `config/api_response_profiles/full.json`
- `config/api_response_profiles/compact.json`
- `config/api_response_profiles/integration.json`
- `config/api_response_schema.json`
- `tests/unit/test_api002_response_profiles.py`
- `docs/API_002_RESPONSE_PROFILES_GUIDE.md`
- `docs/API_002_IMPLEMENTATION_REPORT.md`

## Files Modified

- `api/app.py`
- `api/errors.py`
- `api/response_mapper.py`
- `api/routes/health.py`
- `api/routes/ocr.py`
- `api/schemas.py`
- `docs/API_001_INTEGRATION_GUIDE.md`
- `README.md`
- `artifacts/openapi.json`

## Response-Mapper Audit

API-001 produced a fixed public response containing `document`, `quality`, `pages`, `tests`, `review_queue`, `warnings`, and optional `diagnostics`. It omitted internal token arrays and server paths. PDF page provenance was exposed through page and row fields. Nulls were preserved by default. Diagnostics were controlled only by the request flag.

API-002 keeps this canonical response as the stable intermediate contract and applies profiles only after canonical mapping.

## Profile Format

Profiles are JSON files with:

- profile metadata
- response contract version
- included top-level sections
- test field allowlist
- page field allowlist
- field aliases
- null and empty omission flags
- diagnostics permission
- single-page flattening flag

JSON was selected because no YAML parser is required.

## Profiles Created

- `full`: default, backward-compatible API-001 projection.
- `compact`: reduced response without pages, review queue, or diagnostics.
- `integration`: handoff-friendly aliases and reduced test fields.

## Validation Policy

`api/response_profiles.py` validates built-in profiles and fails fast on invalid config. Validation rejects unknown keys, unsupported versions, unsupported contract versions, unknown top-level sections, unknown test/page fields, duplicate fields, duplicate aliases, alias collisions, unsafe aliases, and unsupported profile names.

Only built-in profile names are accepted. Arbitrary request paths are rejected.

## Field Selection And Aliases

Profiles project only from canonical public fields. Aliases apply only inside test objects and preserve values exactly.

Integration aliases:

- `row_id` -> `id`
- `page_number` -> `page`
- `original_test_name` -> `original_name`
- `canonical_name` -> `test_name`
- `reference_range` -> `normal_range`

## Null/Empty Omission

Omission is recursive on the projected public response. Required envelope fields remain. `false`, `0`, `0.0`, and empty strings are preserved.

## Flattening Policy

Compact and integration profiles may omit the `pages` array for safe single-page successful documents. Multi-page PDFs, partial documents, and page-error cases are not flattened when doing so would hide page-specific state.

## Diagnostics Policy

Diagnostics require both `include_diagnostics=true` and selected profile permission. Full permits diagnostics; compact and integration deny them by default.

## Contract Versioning

API version remains `1.0.0`. Response contract version remains `1.0`. Responses include selected profile metadata.

## Profile Endpoints

- `GET /api/v1/response-profiles`
- `GET /api/v1/response-profiles/{profile_name}`

These endpoints expose safe metadata and no filesystem paths.

## Swagger And OpenAPI

`POST /api/v1/ocr/analyze` now documents `response_profile`. Profile endpoints are included in OpenAPI. Unknown-profile error examples are documented. `artifacts/openapi.json` was regenerated.

## Validation

Commands:

```powershell
python -m pytest tests\unit\test_api002_response_profiles.py -q
python -m pytest tests\unit -q
python scripts\validate_medical_registry.py
python scripts\export_openapi.py
python -m py_compile api\response_profiles.py api\response_mapper.py api\routes\ocr.py api\routes\profiles.py api\routes\health.py api\app.py api\schemas.py api\errors.py tests\unit\test_api002_response_profiles.py
```

Results:

- Focused API-002 tests: 23 passed.
- Full deterministic unit suite: 432 passed.
- Medical registry validation: passed (`enabled_test_count: 40`, `alias_count: 273`, `compact_alias_count: 255`, `conflicts: none`).
- OpenAPI export: passed and regenerated `artifacts/openapi.json`.
- Python syntax validation: passed for changed Python files.

## Tests Not Performed

Live PaddleOCR was not executed. A long-running API server was not started. The runtime PDF pack was not run. The 272-file dataset was not run.

## Runtime API Status

Import, TestClient routes, and OpenAPI generation were validated. No long-running server was started by Codex.

## Backward Compatibility

The `full` profile preserves the API-001 public response behavior by default. OCR logic, OCR model, preprocessing, PDF orchestration, quality scoring, medical registry, diagnosis, KBS, frontend, database, authentication, queues, and deployment were unchanged.

## Known Limitations

- Only built-in repository profiles are supported.
- Profile aliases are shallow and apply only to test objects.
- Custom external profile loading is intentionally not supported in API-002.

## Recommended API-003 Scope Only

API-003 should cover runtime API QA, Swagger completion, security limits, and handoff readiness.
