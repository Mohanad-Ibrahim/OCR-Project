# Final Response Customization Guide

## Default Ordered Report Contract

The default analyze response uses `response_contract_version: "2.0"` and a top-level `report` object.

Default profiles using the ordered report shape:

- `report`
- `compact`
- `integration`

The report shape is implemented in:

```text
api/report_mapper.py
```

Test object fields:

- `order`
- `row_id`
- `page`
- `test_code`
- `name`
- `original_name`
- `value`
- `value_raw`
- `unit`
- `reference_range`
- `flag`
- `needs_review`
- `review_reasons`

## Full/Debug Contract

`response_profile=full` returns detailed data under `data`.

Implementation:

```text
api/response_mapper.py
config/api_response_profiles/full.json
```

Use `full` for debugging and manual review only.

## Profiles

Built-in profile files:

```text
config/api_response_profiles/report.json
config/api_response_profiles/full.json
config/api_response_profiles/compact.json
config/api_response_profiles/integration.json
```

Profiles are registered in:

```text
api/response_profiles.py
BUILTIN_PROFILE_NAMES = ("report", "full", "compact", "integration")
```

Profiles are not auto-discovered.

## Profile JSON Schema

Allowed top-level keys:

- `profile`
- `include`
- `test_fields`
- `page_fields`
- `field_aliases`
- `include_internal_provenance`
- `omit_null_fields`
- `omit_empty_lists`
- `omit_empty_objects`
- `flatten_single_page`

Allowed profile metadata keys:

- `name`
- `version`
- `description`
- `response_contract_version`
- `default`

Allowed full/debug test fields:

- `row_id`
- `page_number`
- `source_type`
- `original_test_name`
- `canonical_name`
- `test_code`
- `value`
- `unit`
- `reference_range`
- `flag`
- `confidence`
- `quality`
- `review_status`
- `warnings`
- `review_reasons`

## Aliases

Aliases are shallow field aliases for configured test fields. They are not recursive.

Example from the historical integration profile:

```json
"field_aliases": {
  "row_id": "id",
  "page_number": "page",
  "original_test_name": "original_name",
  "canonical_name": "test_name",
  "reference_range": "normal_range"
}
```

In API-004, the analyze endpoint returns the ordered report for `integration`; the historical profile aliases remain configuration metadata for compatibility tests and the full projection machinery.

## Config-Only Changes

For full/debug profile projection, configuration can:

- Include or exclude top-level sections.
- Select allowed test fields.
- Select allowed page fields.
- Rename selected test fields with shallow aliases.
- Omit nulls.
- Omit empty lists or objects.
- Permit diagnostics.
- Flatten safe single-page responses.

## Code-Required Changes

Code changes are required to:

- Change the top-level envelope.
- Change `report.tests[]` nested shape.
- Change value parsing semantics.
- Change `reference_range` structure.
- Add calculated fields.
- Change ordering policy.
- Change review semantics.

Primary file for report contract changes:

```text
api/report_mapper.py
```

## Examples

### Rename `name` to `test_name`

Current default report:

```json
{"name": "Hemoglobin"}
```

This requires code in `api/report_mapper.py` because `report.tests[]` is not shaped by `field_aliases`.

After code change:

```json
{"test_name": "Hemoglobin"}
```

Validation:

```powershell
python -m pytest tests\unit\test_api004_auto_bilingual_report.py -q
python scripts\export_openapi.py
python scripts\export_openapi.py --check
```

### Rename `reference_range` to `normal_range`

For `full` profile projection only, add a shallow alias in `config/api_response_profiles/full.json` if `reference_range` is in `test_fields`:

```json
"field_aliases": {
  "reference_range": "normal_range"
}
```

For default report output, this requires code in `api/report_mapper.py`.

### Remove `review_reasons`

Default report: code change in `api/report_mapper.py`.

Full profile: remove `review_reasons` from `config/api_response_profiles/full.json` `test_fields`.

### Keep Only Core Fields in Full Profile

Full profile `test_fields` example:

```json
"test_fields": ["test_code", "canonical_name", "value", "unit"]
```

Validation:

```powershell
python -m pytest tests\unit\test_api002_response_profiles.py -q
python -m pytest tests\unit\test_api004_auto_bilingual_report.py -q
```

## Adding a New Profile

1. Copy an existing JSON profile.
2. Rename the file.
3. Update `profile.name`.
4. Keep `profile.version` as a supported value.
5. Choose `response_contract_version` from supported versions.
6. Use allowed section and field names only.
7. Add safe aliases if needed.
8. Register the name in `BUILTIN_PROFILE_NAMES`.
9. Add tests.
10. Export/check OpenAPI.
11. Restart API.
12. Verify `/api/v1/response-profiles`.

## Versioning

Current API version:

```text
1.0.0
```

Current default response contract:

```text
2.0
```

The explicit `full` profile preserves detailed API-001/API-002 style data but the envelope still reports the active API response contract from API settings.

## Validation

Use:

```powershell
python -m pytest tests\unit\test_api002_response_profiles.py -q
python -m pytest tests\unit\test_api004_auto_bilingual_report.py -q
python scripts\export_openapi.py
python scripts\export_openapi.py --check
python scripts\check_api_runtime.py
```

## Migration Warnings

- Normal integrations should consume `payload.report`.
- `payload.data` exists only for explicit `response_profile=full`.
- Do not add OCR tokens, bounding boxes, paths, or debug image paths to default report responses.
- Contract changes require OpenAPI and integration documentation updates.
