# OCR-005 Validation Guide

## Purpose

OCR-005 adds a conservative field-validation layer for laboratory table output. It preserves raw OCR text and adds parsed representations, confidence evidence, warning codes, and row review status.

The system does not guess unreadable medical values, replace lab-provided reference ranges, or correct OCR mistakes automatically.

## Raw Versus Parsed Fields

Existing simple row fields remain as convenience projections:

- `test_name`
- `result_value`
- `unit`
- `reference_range`
- `flag`

Each final row also includes validation metadata with:

- raw field text
- normalized text where safe
- parsed structured value when safe
- validation status
- OCR confidence from source tokens
- warning codes
- row review status

Parsed values never overwrite raw OCR values.

## Field Statuses

Common statuses include:

- `valid`
- `valid_text`
- `valid_comparator`
- `unknown_plausible`
- `ambiguous`
- `invalid`
- `invalid_or_misaligned`
- `missing`
- `needs_review`

## Warning Codes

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

Per-field OCR confidence is calculated as the minimum available source-token confidence for that field.

Thresholds:

- high: `>= 0.90`
- medium: `>= 0.70 and < 0.90`
- low: `>= 0.45 and < 0.70`
- critically low: `< 0.45`

Low confidence never deletes a row. It produces warnings and can move the row to `needs_review`.

## Row Review Status

Rows are assigned one of:

- `accepted`: valid structured row with no review warnings.
- `accepted_with_warnings`: usable row with non-critical warnings such as an unknown but plausible unit.
- `needs_review`: low confidence, malformed range, unparseable result, numeric-only unit, unresolved test name, or suspected alignment issue.
- `rejected`: non-result structural rows, comments, narrative rows, footers, or noise.

Unknown structured medical rows are preserved and normally marked `needs_review`.

## Unknown Structured Rows

Example:

```text
UNKNOWN BIOMARKER | 12.5 | ng/mL | 5-20
```

Expected behavior:

- row remains in output
- raw test name remains unchanged
- `canonical_name` is `null`
- `test_code` is `null`
- result parses as `12.5`
- unit is preserved and validated
- range parses as `5-20`
- `normalization_status` is `unresolved`
- `review_status` is `needs_review`
- warning includes `unresolved_test_name`

## Why Values Are Not Guessed

OCR artifacts such as `SRNN`, numeric-only unit `8`, or malformed range `1.54.5` are preserved and flagged. The system does not infer missing digits, move fields across rows, or replace the laboratory-provided value with external medical knowledge.

Future UI review should display raw text, parsed value, confidence, warnings, and review status so a human can confirm or correct the extracted data.
