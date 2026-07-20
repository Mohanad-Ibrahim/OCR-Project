# API-004 Implementation Report

## Status

PASS.

## Files Created

- `ocr/model_provider.py`
- `api/report_mapper.py`
- `tests/unit/test_api004_auto_bilingual_report.py`
- `docs/API_004_IMPLEMENTATION_REPORT.md`

## Files Modified

- `api/config.py`
- `api/errors.py`
- `api/schemas.py`
- `api/routes/ocr.py`
- `api/routes/health.py`
- `api/services/ocr_service.py`
- `api/response_profiles.py`
- `config/api_response_profiles/compact.json`
- `config/api_response_profiles/full.json`
- `config/api_response_profiles/integration.json`
- `config/api_response_profiles/report.json`
- `config/api_response_schema.json`
- `scripts/check_api_runtime.py`
- `scripts/run_api_smoke.py`
- `runtime_api_test_pack/run_api_runtime_pack.py`
- `runtime_api_test_pack/README.md`
- `tests/unit/test_api001_fastapi.py`
- `tests/unit/test_api002_response_profiles.py`
- `tests/unit/test_api003_runtime_qa.py`
- `README.md`
- `docs/PROJECT_HANDOFF_GUIDE.md`
- `docs/DEVELOPER_CUSTOMIZATION_GUIDE.md`
- `docs/INTEGRATION_CHECKLIST.md`
- `docs/API_001_INTEGRATION_GUIDE.md`
- `docs/API_002_RESPONSE_PROFILES_GUIDE.md`
- `docs/API_003_MANUAL_RUNTIME_GUIDE.md`
- `docs/API_003_SECURITY_AND_LIMITS.md`
- `artifacts/openapi.json`

## Previous Language Behavior

The public analyze endpoint accepted a `language` multipart field with `en` or `ar`. The API passed that value into `AppSettings.paddle_lang` and the OCR engine cache.

## New Automatic Bilingual Behavior

The supported public analyze request no longer has a `language` field. The API uses internal `language=auto`. Native-text PDFs can avoid OCR initialization. OCR-required image/scanned paths use a lazy cached auto-bilingual OCR provider.

## Model Caching Behavior

`ocr/model_provider.py` owns model caching. It initializes lazily, uses one cache entry per recognizer configuration, serializes first initialization with a lock, exposes test diagnostics, and is not touched by health, readiness, Swagger, or OpenAPI generation.

## Mixed-Language Strategy

The current implementation avoids running the full OCR pipeline twice. It uses a single cached auto-bilingual recognizer configuration for OCR-required requests and relies on existing line/row reconstruction, Arabic logical Unicode handling, Latin unit preservation, registry aliases, and validation. Region-level detector/recognizer splitting is not implemented in API-004 because the current pipeline accepts one OCR object and deeper changes would risk broad OCR behavior changes.

## Detection/Recognition Reuse

Preprocessing, OCR invocation, detection, row reconstruction, normalization, validation, and quality scoring run once per request. The implementation does not run two complete pipelines per upload.

## New Response Contract

Default response contract version is `2.0`. The default response contains a top-level `report` object instead of large `data` sections.

## Ordering Policy

Tests are ordered by page number, row vertical metadata when available, and deterministic `row_id` fallback. The API does not sort tests alphabetically by canonical name.

## Value Mapping

Numeric parsed results are returned as JSON numbers. Deterministic text results are returned as strings. Missing or unusable values return `null`. `value_raw` always preserves the extracted raw value.

## Unit Mapping

The report uses the normalized unit when available, otherwise raw unit text. Latin units such as `mg/dL` and `g/dL` are preserved.

## Reference-Range Mapping

Intervals map to `min` and `max`. Upper-bound comparators map to `max` and `operator`. Lower-bound comparators map to `min` and `operator`. Unparseable ranges preserve `raw` and leave numeric boundaries `null`.

## Review Mapping

Report-level fields: `needs_review`, `review_count`. Test-level fields: `needs_review`, `review_reasons`.

## Removed Public Fields

The default report response omits OCR token arrays, bounding boxes, cell token evidence, merge metadata, alignment diagnostics, candidate scores, page dimensions, full quality evidence, duplicated review queue, server paths, and temporary paths.

## Retained Full/Debug Behavior

`response_profile=full` explicitly returns the detailed canonical debug response under `data`. `report`, `compact`, and `integration` return the ordered minimal report contract.

## Swagger And OpenAPI Changes

Swagger no longer documents `language` as an analyze form field. It documents automatic Arabic/English behavior, mixed-language support, lazy cached OCR models, ordered report response, reference range forms, review behavior, and error envelopes.

## Documentation Changes

README and handoff/integration/runtime docs were updated for the breaking API-004 public contract change.

## Validation

Commands:

```powershell
python -m pytest tests\unit\test_api004_auto_bilingual_report.py -q
python -m pytest tests\unit -q
python scripts\validate_medical_registry.py
python scripts\export_openapi.py
python scripts\export_openapi.py --check
python scripts\check_api_runtime.py
python -m py_compile ocr\model_provider.py api\report_mapper.py api\config.py api\errors.py api\schemas.py api\routes\ocr.py api\routes\health.py api\services\ocr_service.py api\response_profiles.py scripts\check_api_runtime.py scripts\run_api_smoke.py runtime_api_test_pack\run_api_runtime_pack.py tests\unit\test_api004_auto_bilingual_report.py
```

Results:

- Focused API-004 tests: `11 passed in 3.10s`.
- Focused API regression tests: `76 passed in 5.28s`.
- Full unit suite: `449 passed, 7 skipped in 29.20s`.
- Registry validation: `schema_version: 1.0`, `enabled_test_count: 40`, `alias_count: 273`, `compact_alias_count: 255`, `conflicts: none`.
- OpenAPI export: passed and wrote `artifacts/openapi.json`.
- OpenAPI check: passed, artifact current.
- API runtime import/readiness check: `API runtime check: PASS`.
- Py compile: passed for changed Python files.

## Tests Not Performed

Real PaddleOCR runtime, long-running API server, runtime API pack, runtime PDF pack, full dataset, and package installation were not performed.

## Runtime Status

Import, OpenAPI generation, readiness, and TestClient API behavior are validated without OCR initialization.

## Backward Compatibility And Breaking Changes

Intentional breaking changes:

- Public callers no longer provide `language`.
- Default response uses `report` instead of `data`.
- Default response contract version is `2.0`.
- `integration` now returns the ordered minimal report contract.

Compatible behavior retained:

- `response_profile=full` remains available for detailed debugging.
- OCR normalization, PDF orchestration, quality scoring, medical registry behavior, and medical rules were not broadly rewritten.

## Migration Instructions

Receiving backend changes:

1. Stop sending `language`.
2. Read `payload.report` instead of `payload.data` for default/integration responses.
3. Iterate `payload.report.tests` in order.
4. Use `test.name`, `test.original_name`, `test.value`, `test.value_raw`, `test.unit`, `test.reference_range`, `test.needs_review`, and `test.review_reasons`.
5. Request `response_profile=full` only for debug/manual inspection.

## Known Limitations

Region-level detector/recognizer routing is not implemented. The auto-bilingual path uses one cached OCR recognizer configuration to avoid duplicated full pipeline runs. Runtime validation with real Arabic/English scans should be performed before production rollout.

## Unchanged Components

Diagnosis, KBS, frontend, database, authentication, queues, OCR normalization, PDF orchestration, medical rules, and deployment were unchanged.
