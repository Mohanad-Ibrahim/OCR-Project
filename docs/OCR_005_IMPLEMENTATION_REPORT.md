# OCR-005 Implementation Report

## Status

PASS

## Files Created

- `postprocessing/field_validation.py`
- `tests/unit/test_ocr005_field_validation.py`
- `docs/OCR_005_VALIDATION_GUIDE.md`
- `docs/OCR_005_MANUAL_RUN_GUIDE.md`
- `docs/OCR_005_IMPLEMENTATION_REPORT.md`

## Files Modified

- `core/models.py`
- `postprocessing/row_postprocessor.py`
- `exporters/json_exporter.py`
- `exporters/html_exporter.py`
- `evaluation/reporting.py`
- `pipeline.py`
- `scripts/run_manual_baseline.py`

## Current Field Architecture Found

- Raw cell text is produced in `layout/row_builder.py` and stored in `RawTableRow.cells`.
- Per-field OCR token evidence is stored in `RawTableRow.cell_tokens`.
- Existing postprocessing normalizes result, unit, reference range, flag, and test name in `postprocessing/row_postprocessor.py`.
- Row-level confidence exists as `RawTableRow.avg_confidence`, but field-level confidence was not summarized.
- Final JSON preserved simple fields but did not include parsed values, confidence evidence, stable warning codes, or row review status.

## Parsers Added

Added deterministic parsers for:

- numeric result values
- comparator result values
- textual result values
- simple ratios
- interval reference ranges
- comparator reference ranges
- textual/conditional reference ranges
- recognized, unknown-plausible, malformed, missing, and numeric-only units

Malformed values are never silently corrected. Examples:

- `.5-20` parses low as `0.5` but emits `ambiguous_leading_decimal`.
- `1.54.5` is not converted to an interval and emits `malformed_reference_range`.
- `SRNN` is not parsed as numeric and emits `unparseable_result`.
- unit `8` emits `numeric_only_unit` and `field_alignment_suspected`.

## Validation Statuses Added

Supported field statuses include:

- `valid`
- `valid_text`
- `valid_comparator`
- `unknown_plausible`
- `ambiguous`
- `invalid`
- `invalid_or_misaligned`
- `missing`
- `needs_review`

## Warning Codes Added

Stable warning codes include:

- `missing_result`
- `unparseable_result`
- `ambiguous_result`
- `low_result_confidence`
- `critically_low_result_confidence`
- `malformed_reference_range`
- `reversed_reference_range`
- `ambiguous_leading_decimal`
- `low_reference_range_confidence`
- `missing_unit`
- `unknown_unit`
- `malformed_unit`
- `numeric_only_unit`
- `low_unit_confidence`
- `field_alignment_suspected`
- `unresolved_test_name`
- `merged_row_review_recommended`

## Confidence Policy

Field confidence is calculated as the minimum available source-token confidence for that field.

Thresholds:

- high: `>= 0.90`
- medium: `>= 0.70 and < 0.90`
- low: `>= 0.45 and < 0.70`
- critically low: `< 0.45`

Low confidence does not delete or alter OCR output. It emits warnings and can require review.

## Row Review-Status Policy

Rows are assigned:

- `accepted`
- `accepted_with_warnings`
- `needs_review`
- `rejected`

Only non-result structural rows, comments, narrative rows, footers, or noise are rejected. Unknown medical names and unparseable fields preserve the row and normally produce `needs_review`.

## Unknown Structured-Row Behavior

Unknown structured rows remain in output. Example:

```text
UNKNOWN BIOMARKER | 12.5 | ng/mL | 5-20
```

Expected:

- raw test name preserved
- `canonical_name` is `null`
- `test_code` is `null`
- result parses as `12.5`
- unit and range are preserved
- `normalization_status` is `unresolved`
- `review_status` is `needs_review`
- warning includes `unresolved_test_name`

Registry failure never deletes an otherwise valid structured row.

## Output Updates

- Final row JSON now includes `validation`.
- Postprocessing metadata now includes `field_validation`, `review_status`, and `validation_warnings`.
- HTML output shows raw/parsed/status/warnings and highlights rows needing review.
- Human review output includes review status and warning codes where available.
- Pipeline output includes optional `validation_summary`.
- Manual baseline document metadata carries `validation_summary`.

## Tests Performed

Static validation:

```powershell
python -m py_compile postprocessing\field_validation.py postprocessing\row_postprocessor.py postprocessing\normalizers.py core\models.py exporters\json_exporter.py exporters\html_exporter.py evaluation\reporting.py pipeline.py scripts\run_manual_baseline.py tests\unit\test_ocr005_field_validation.py
```

Result: PASS

Registry validation:

```powershell
python scripts\validate_medical_registry.py
```

Result: PASS

Output:

```text
schema_version: 1.0
enabled_test_count: 33
alias_count: 184
compact_alias_count: 164
conflicts: none
```

Deterministic unit tests:

```powershell
python -m pytest tests\unit
```

Result: PASS, 122 passed

## Tests Not Performed

Runtime OCR/manual baseline was not executed for OCR-005.

## Expected Baseline Changes

`renal_01`:

- Blood Urea Nitrogen raw reference range `.5-20` should remain raw and emit `ambiguous_leading_decimal`.

`cbc_03`:

- Hematocrit raw result `62` should remain `62`, parse numerically, and require review if field confidence remains critically low.
- Corrupted OCR such as `SRNN` should remain raw and unparsed.
- Numeric-only unit `8` should be flagged.
- Malformed range `1.54.5` should remain raw and emit `malformed_reference_range`.

## Scope Confirmation

OCR, preprocessing, PDF behavior, Arabic/RTL handling, header detection, column detection, row merging, KBS integration, API endpoints, medical diagnosis, and medical interpretation were unchanged.

## Recommended OCR-006 Scope Only

Adaptive preprocessing selection and low-quality image recovery without changing validated output contracts.
