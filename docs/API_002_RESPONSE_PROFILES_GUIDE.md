# API-002 Response Profiles Guide

## Canonical Public Response

The API first maps internal OCR output into the canonical API-001 public response. This canonical response contains document metadata, quality, pages, tests, review queue, warnings, and optional diagnostics.

Profiles are applied only after this canonical mapping:

```text
Internal OCR result -> canonical public response -> profile projection -> response envelope
```

Profiles never read arbitrary internal OCR keys and cannot expose raw token arrays or server paths.

## Profile Files

Built-in profiles live in:

```text
config/api_response_profiles/
  report.json
  full.json
  compact.json
  integration.json
```

The profile schema summary is documented in:

```text
config/api_response_schema.json
```

JSON is used because no YAML parser is required.

## Built-In Profiles

`report` is the API-004 default. It returns the ordered minimal top-level `report` object for normal application integration.

`full` explicitly preserves the API-001/API-002 detailed public response shape under `data`. It keeps document, quality, pages, tests, review queue, warnings, provenance, null fields, and empty lists. Diagnostics are allowed only when the request also sets `include_diagnostics=true`.

`compact` and `integration` are accepted aliases for the API-004 ordered minimal `report` contract at the analyze endpoint.

The historical API-002 projection helpers still validate the built-in profile files for compatibility tests, but normal callers should consume `payload.report`.

## Field Allowlists

Top-level sections are limited to:

- `document`
- `quality`
- `pages`
- `tests`
- `review_queue`
- `warnings`
- `diagnostics`

Test fields are limited to the public canonical test fields. Page fields are limited to public page fields. Profiles cannot request arbitrary internal keys.

## Aliases

Aliases apply only to configured test fields. Aliases must be safe JSON keys, unique, and collision-free. They cannot contain path separators, dots, brackets, or whitespace-only names.

Aliases do not mutate internal OCR data or canonical public data.

## Null And Empty Omission

Profiles support:

- `omit_null_fields`
- `omit_empty_lists`
- `omit_empty_objects`

Omission is applied only to the projected public response. Required envelope fields are always retained. False, numeric zero, `0.0`, and empty strings are not removed.

## Flattening

Profiles can set `flatten_single_page=true`.

Flattening is safe only when:

- the document has one page
- document status is `success`
- no page-specific errors would be hidden

Multi-page PDFs and partial documents are not flattened unsafely. Tests retain page provenance when configured.

## Diagnostics

Diagnostics appear only when both conditions are true:

- request form field `include_diagnostics=true`
- selected profile permits diagnostics

Compact and integration profiles deny diagnostics by default.

## Versioning

API-004 keeps API version `1.0.0` and sets the default response contract version to `2.0`. The explicit `full` debug response remains on contract `1.0`.

Responses include:

```json
"response_profile": {
  "name": "report",
  "version": "1.0"
}
```

## Startup Validation

Built-in profiles are validated at import/startup. Invalid built-in profile configuration fails fast. Readiness reports profile status and count.

## Editing Profiles Safely

Edit only files under `config/api_response_profiles/`. Keep fields inside the documented allowlists. Run:

```powershell
python -m pytest tests\unit\test_api002_response_profiles.py -q
python scripts\export_openapi.py
```

## Limitations

Only built-in profiles are supported. The profile layer does not alter OCR processing, confidence scoring, validation, diagnosis, KBS, frontend, database, queues, or deployment.
