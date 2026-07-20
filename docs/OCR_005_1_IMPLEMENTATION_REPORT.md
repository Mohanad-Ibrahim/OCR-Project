# OCR-005.1 Implementation Report

## Status

PASS

## Root Cause

`parse_result_value(...)` applied result confidence warnings to valid numeric, comparator, ratio, and textual parse paths, but returned early for invalid alphabetic and ambiguous parse paths. As a result, `SRNN` emitted `unparseable_result` but skipped `critically_low_result_confidence`.

## Fix Applied

Result confidence warnings are now applied independently for non-missing invalid and ambiguous result fields.

Required example now emits both codes:

```json
{
  "raw": "SRNN",
  "parsed": null,
  "status": "invalid",
  "confidence": 0.3698,
  "warnings": [
    "unparseable_result",
    "critically_low_result_confidence"
  ]
}
```

Missing result fields continue to emit `missing_result` only when there is no OCR token confidence evidence.

## Files Created

- `docs/OCR_005_1_IMPLEMENTATION_REPORT.md`

## Files Modified

- `postprocessing/field_validation.py`
- `tests/unit/test_ocr005_field_validation.py`

## Tests Added

- Invalid alphabetic result with critically low confidence emits `unparseable_result` and `critically_low_result_confidence`.
- Invalid result with low confidence emits `low_result_confidence`.
- Invalid result with high confidence emits `unparseable_result` only.
- Textual result with low confidence receives a confidence warning.
- Missing result without evidence does not receive a confidence warning.
- Warning codes are not duplicated.
- Row review status remains `needs_review`, and row-level warnings include both parse and confidence warnings.

## Validation

Unit tests:

```powershell
python -m pytest tests\unit -q
```

Result: PASS, 127 passed

Registry validation:

```powershell
python scripts\validate_medical_registry.py
```

Result: PASS

```text
schema_version: 1.0
enabled_test_count: 33
alias_count: 184
compact_alias_count: 164
conflicts: none
```

## Runtime OCR

Runtime OCR was not executed for OCR-005.1.

## Scope Confirmation

OCR, preprocessing, PDF behavior, API behavior, row reconstruction, registry data, and KBS behavior were unchanged.
