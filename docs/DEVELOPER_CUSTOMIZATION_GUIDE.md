# Developer Customization Guide

## Medical Test Registry

Preferred file:

```text
medical_registry/tests.v1.json
```

Required fields:

- `test_code`
- `canonical_name`
- `category`
- `aliases`
- `compact_aliases`
- `expected_unit_families`
- `result_kind`
- `context_rules`
- `notes`
- `enabled`

Validation:

```powershell
python scripts\validate_medical_registry.py
```

Rules:

- Keep `test_code` stable once integrations consume it.
- Add English and Arabic aliases as normal UTF-8 strings.
- Do not manually reverse Arabic text.
- Avoid vague aliases that can collide.
- Use `compact_aliases` only when collision risk is understood.
- Preserve `schema_version: "1.0"`.

## Unit Normalization

Unit aliases live in:

```text
postprocessing/dictionaries.py
```

Edit `UNIT_DICTIONARY` to map aliases to a canonical unit. `normalize_unit()` in `postprocessing/normalizers.py` uses similarity matching. `validate_unit()` in `postprocessing/field_validation.py` decides whether a unit is valid, unknown plausible, invalid, missing, or misaligned.

Validation:

```powershell
python -m pytest tests\unit\test_ocr005_field_validation.py -q
python -m pytest tests\unit -q
```

## Response Profiles

For the final API-004 response contract and profile customization workflow, see `docs/FINAL_RESPONSE_CUSTOMIZATION_GUIDE.md`.

Profile files:

```text
config/api_response_profiles/full.json
config/api_response_profiles/compact.json
config/api_response_profiles/integration.json
config/api_response_profiles/report.json
```

The API-004 default response is produced by `api/report_mapper.py` and returned under `report`. Edit response profile files for built-in profile metadata/projection compatibility; edit the report mapper for the minimal public report shape.

Validation:

```powershell
python -m pytest tests\unit\test_api002_response_profiles.py -q
python scripts\export_openapi.py
python scripts\export_openapi.py --check
```

## Adding A Profile

API response profiles are built-in only.

Steps:

1. Copy an existing profile JSON.
2. Update `profile.name`.
3. Add the profile name to `BUILTIN_PROFILE_NAMES` in `api/response_profiles.py`.
4. Add tests for projection and endpoint behavior.
5. Regenerate OpenAPI.
6. Verify `GET /api/v1/response-profiles`.

This is a public contract change.

## API Limits

Operational limits are environment-backed in `api/config.py` and listed in `.env.example`.

Common safe local changes:

- `API_MAX_UPLOAD_BYTES`
- `API_MAX_PDF_PAGES`
- `API_REQUEST_TIMEOUT_SECONDS`
- `API_MAX_CONCURRENT_OCR_REQUESTS`
- `API_CORS_ORIGINS`

Run:

```powershell
python -m pytest tests\unit\test_api003_runtime_qa.py -q
python scripts\check_api_runtime.py
```

## Debug Images

Default processing does not save preprocessing-step images or annotated PNGs. Keep `SAVE_DEBUG_IMAGES=false` for normal development, tests, and API use.

If local visual debugging is necessary, enable `SAVE_DEBUG_IMAGES=true` temporarily. Debug images are written only to ignored local output folders and must not be committed.

For CPU/GPU device details, see `docs/CPU_GPU_CONFIGURATION_GUIDE.md`.

## Quality Settings

Quality and confidence logic is in:

- `quality/config.py`
- `quality/scoring.py`
- `quality/review_queue.py`
- `quality/reason_codes.py`

Changing thresholds can affect review priority and downstream workflow. Treat as high risk.

Validation:

```powershell
python -m pytest tests\unit\test_ocr009_quality_scoring.py -q
python -m pytest tests\unit -q
```

## High-Risk Areas

Do not casually modify:

- `preprocessing.py`
- `layout/`
- `input/pdf_loader.py`
- `ocr/`
- `pipeline.py`
- `quality/scoring.py`

These areas affect OCR behavior and require full regression testing plus manual runtime checks.
