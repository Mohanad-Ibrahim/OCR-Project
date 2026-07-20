# OCR-006.1 Implementation Report

## Status

PASS.

## Files Created

- `layout/anchored_rows.py`
- `tests/unit/test_ocr0061_anchored_rows.py`
- `docs/OCR_006_1_ALIGNMENT_GUIDE.md`
- `docs/OCR_006_1_IMPLEMENTATION_REPORT.md`

## Files Modified

- `layout/row_builder.py`
- `postprocessing/field_validation.py`
- `pipeline.py`

## Root Cause

After OCR-006 removed vertically oversized result tokens from trusted assignment, some low-quality rows were left with only test-name and supporting unit/range evidence. Reconstruction still operated primarily from physical line candidates, so detached field-only evidence and surviving rows could drift by row-list position rather than stable test-name geometry.

## Anchor Model

OCR-006.1 creates stable anchors from meaningful non-structural test-name candidates before assigning structured fields. Each anchor stores a deterministic `anchor_id`, source line id, raw name, bbox, center y, row band, assigned token ids, multi-row token ids, and status.

## Row-Band Policy

Anchors are sorted vertically. Internal row boundaries are midpoints between neighboring anchor centers. First and last boundaries use robust median row spacing, with large spacing outliers filtered out. A small proportional tolerance is added to avoid boundary instability.

## Token Assignment Tie-Break

Normal structured-field tokens are assigned to at most one row using:

1. Largest vertical overlap ratio.
2. Token center inside the row band.
3. Shortest distance to anchor center.
4. Stable anchor order.

No field is assigned by sequential row index.

## Multi-Row Policy

Existing OCR-006 multi-row token detection is preserved. Multi-row tokens remain untrusted, keep raw text in source evidence, attach to intersected anchors, and add `multi_row_token_detected` plus `field_alignment_suspected`.

## Partial-Row Policy

Rows with a meaningful test name plus result, unit, range, flag, or multi-row evidence are retained. Missing results now produce `needs_review` rather than accepted-with-warnings. Headings, comments, footers, punctuation-only rows, and noise remain rejected.

## Diagnostics

Per-row diagnostics are exposed under `merge_metadata.alignment`. Document-level diagnostics are exposed in `row_reconstruction.row_alignment_summary` and top-level `row_alignment_summary`.

## Tests Performed

Commands:

```powershell
python -m py_compile layout\row_builder.py layout\anchored_rows.py layout\multi_row_tokens.py postprocessing\row_postprocessor.py postprocessing\field_validation.py tests\unit\test_ocr0061_anchored_rows.py
python -m pytest tests\unit\test_ocr0061_anchored_rows.py -q
python -m pytest tests\unit -q
python scripts\validate_medical_registry.py
```

Results:

- OCR-006.1 focused tests: 38 passed.
- Full unit suite: 227 passed.
- Registry validation: schema 1.0, 33 enabled tests, 184 aliases, 164 compact aliases, no conflicts.

## Tests Not Performed

Runtime OCR was not executed.

## Expected Manual Runtime Behavior

For `cbc_03`, Eosinophils should retain `06` and `1-8`; Monocytes should retain `03` and `1-6`; Basophils, Hematocrit, MCV, MCH, MCHC, and Platelets should remain independent partial rows when result tokens are unreadable; multi-row `82` and `N` should not be trusted results; affected rows should be `needs_review`; output should remain top-to-bottom.

Renal, cbc_01, and cbc_02 complete-row behavior should remain stable, including MCHC/RDW multiline merging, WBC and DIFFERENTIALCOUNT separation, section-heading rejection, and Comments rejection.

## Backward Compatibility

OCR-005 and OCR-006 JSON contracts remain compatible because all alignment diagnostics are optional additions. OCR behavior, preprocessing behavior, PDF behavior, Arabic/RTL reconstruction, API behavior, frontend behavior, registry semantics, KBS, and generated dataset files were unchanged.

Recommended OCR-007 scope only: Arabic and RTL-aware line reconstruction, column interpretation, bilingual headers, mixed Arabic-English laboratory rows, and logical Unicode output.
