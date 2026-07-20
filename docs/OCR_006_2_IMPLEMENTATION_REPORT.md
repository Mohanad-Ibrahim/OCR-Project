# OCR-006.2 Implementation Report

## Status

PASS.

## Files Created

- `tests/unit/test_ocr0062_column_alignment.py`
- `docs/OCR_006_2_COLUMN_ALIGNMENT_GUIDE.md`
- `docs/OCR_006_2_IMPLEMENTATION_REPORT.md`

## Files Modified

- `layout/anchored_rows.py`
- `layout/row_builder.py`
- `postprocessing/field_validation.py`

## Root Cause

OCR-006.1 used stable test-name anchors, but supporting fields were still scored against row bands centered on the test-name baseline. In `cbc_03`, unit and reference-range columns are consistently lower than the test-name baseline, so ranges near boundaries could score better for the next row. The last row could then absorb multiple remaining range tokens.

The cbc_01 RDW regression had a separate cause: low-confidence punctuation noise (`-:.`) remained in the trusted result field and was concatenated with `12.8`.

## Column-Offset Calibration

The aligner now estimates per-column vertical offsets:

- `result_value`
- `unit`
- `reference_range`
- `flag`

Each offset is the median of eligible `field_token_center_y - anchor_center_y` calibration pairs. Eligibility excludes low-confidence tokens, punctuation/noise, abnormal-height tokens, multi-row evidence, and implausible offsets. Columns with fewer than two calibration pairs fall back to zero offset and report fallback diagnostics.

## Field Assignment Scoring

For each anchor and semantic field, the expected center is `anchor_center_y + estimated_column_offset_y`. Assignment uses field-specific windows and selects by overlap, center-in-window, distance to expected center, and stable anchor order. A token can be trusted by only one row and one field.

## Fallback Behavior

If calibration is insufficient for a column, OCR-006.1-style geometry is used by setting the offset to `0.0`. The fallback is explicit in `column_alignment`.

## Ambiguity Policy

Near-equal two-row matches are not forced. The token is preserved under `ambiguous_field_evidence`; affected rows receive `ambiguous_row_assignment` and `field_alignment_suspected`, and the token is not included in trusted field text.

## Concatenation Policy

Tokens are de-duplicated by source token id. Final text concatenation only uses tokens assigned to the same row and same semantic field, sorted deterministically by y/x geometry. Neighboring-row ranges are not concatenated after field-specific assignment.

## Punctuation-Noise Policy

Low-confidence punctuation fragments with no letters or digits are ignored as trusted content unless they are medically meaningful comparators, signs, decimal separators, percent units, or range delimiters. Ignored tokens are preserved diagnostically.

## Diagnostics Added

Document-level row alignment summary now includes:

- `column_alignment`
- `token_assignment_diagnostics`
- `ignored_noise_token_count`
- `ignored_noise_tokens`
- `ambiguous_assignment_count`

Rows expose optional alignment diagnostics through `merge_metadata.alignment`, plus ambiguous and ignored-noise evidence in validation source evidence.

## Tests Performed

Commands:

```powershell
python -m py_compile layout\anchored_rows.py layout\row_builder.py layout\multi_row_tokens.py postprocessing\field_validation.py pipeline.py
python -m pytest tests\unit\test_ocr0062_column_alignment.py -q
python -m pytest tests\unit -q
python scripts\validate_medical_registry.py
```

Results:

- OCR-006.2 focused tests: 47 passed.
- Full unit suite: 274 passed.
- Registry validation: schema 1.0, 33 enabled tests, 184 aliases, 164 compact aliases, no conflicts.

## Tests Not Performed

Runtime OCR was not executed.

## Expected Manual Runtime Results

Expected after manual fixed `warped` run:

- `renal_01`: 13 rows, no meaningful regression.
- `cbc_01`: RDW result remains `12.8`; punctuation noise does not prefix the result; MCHC and RDW multiline names remain correct.
- `cbc_02`: 16 result rows; percentage and absolute sections stable; Comments excluded.
- `cbc_03`: Basophils `%` / `0-1`, Hematocrit `vol%` / `40-50`, MCV `fL` / `78-92`, MCH `Pg` / `28-32`, MCHC `%` / `30-36`, Platelets `lakhs/cumm` / `1.5-4.5`; `82` and `N` remain untrusted; no guessed results.

## Backward Compatibility

OCR-005, OCR-006, and OCR-006.1 contracts remain compatible because new fields are optional diagnostics. Preprocessing, PDF behavior, Arabic/RTL reconstruction, API behavior, frontend behavior, registry semantics, KBS, and generated dataset behavior were unchanged.

Recommended OCR-007 scope only: Arabic/RTL-aware line reconstruction, bilingual header interpretation, mixed-script row assembly, logical Unicode output, and Arabic test-name registry aliases.
