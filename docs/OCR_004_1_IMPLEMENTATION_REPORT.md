# OCR-004.1 Implementation Report

## Status

PASS

## Exact Runtime Defect

Manual baseline `20260719_192006_cadf7810` exposed one false merge in `cbc_03`:

```text
WBCCOUNT
DIFFERENTIALCOUNT
```

Incorrect result:

```text
WBCCOUNT DIFFERENTIALCOUNT
```

Expected result:

- `WBCCOUNT` remains the WBC medical row.
- It normalizes to `White Blood Cells / Leukocytes`.
- `DIFFERENTIALCOUNT` is classified as `section_heading`.
- `DIFFERENTIALCOUNT` is rejected from final medical rows.

## Root Cause

Row-role classification recognized spaced headings such as `DIFFERENTIAL COUNT`, but did not recognize compact OCR variants such as `DIFFERENTIALCOUNT`. The OCR-004 continuation classifier therefore treated the compact heading as a name-only continuation candidate.

## Files Changed

- `postprocessing/row_roles.py`
- `layout/row_builder.py`
- `postprocessing/row_postprocessor.py`
- `postprocessing/normalizers.py`
- `tests/unit/test_ocr004_continuation_merging.py`
- `docs/OCR_004_1_MANUAL_RUN_GUIDE.md`
- `docs/OCR_004_1_IMPLEMENTATION_REPORT.md`

## Compact Heading Aliases Added

Structural row-role recognition now supports compact and punctuation variants for:

- `DIFFERENTIALCOUNT`
- `DIFFERENTIALLEUCOCYTECOUNT`
- `DIFFERENTIALLEUCOCYTECOUNT(%)`
- `DIFFERENTIALLEUCOCYTECOUNT(ABSOLUTE)`
- `MORPHOLOGICALEVALUATION`
- `BLOODCOUNTWITHOUTINDICES`
- `COMPLETEBLOODCOUNT`

Spaced forms remain supported.

## Merge Guard Added

Before merging a name-only line, the continuation classifier now checks structural heading recognition using spaced and compact row-role comparison. If matched, merge is blocked with deterministic reason:

```text
blocked_structural_heading_compact_match
```

The primary medical row remains unchanged.

## Unresolved Structured-Row Preservation

Added explicit regression coverage for:

```text
UNKNOWN BIOMARKER | 12.5 | mg/L | 5-20
```

Expected behavior:

- row remains in final output
- raw test name is preserved
- `canonical_name` is `null`
- `test_code` is `null`
- `normalization_status` is `unresolved`
- result, unit, and range remain associated with the row

For registry-unresolved test names only, raw unit and reference-range text are preserved rather than being canonicalized by unrelated unit/range normalization.

## Deterministic Test Results

OCR-004 continuation tests:

```powershell
python -m pytest tests\unit\test_ocr004_continuation_merging.py
```

Result: PASS, 37 passed

All unit tests:

```powershell
python -m pytest tests\unit
```

Result: PASS, 112 passed

## Runtime OCR

Runtime OCR was not executed for OCR-004.1.

## Expected Baseline Change

For `cbc_03`:

- `WBCCOUNT DIFFERENTIALCOUNT` should disappear.
- `WBCCOUNT` should normalize to `White Blood Cells / Leukocytes`.
- `DIFFERENTIALCOUNT` should be rejected as a section heading.
- Downstream differential rows should remain independent rows.

## Scope Confirmation

OCR, preprocessing, PDF behavior, Arabic/RTL handling, header detection, column reconstruction, result parsing, reference-range parsing, unit parsing for resolved rows, API behavior, and KBS integration were unchanged.

## Manual Command

```powershell
C:\Users\Mohanad\.conda\envs\env311\python.exe scripts\run_manual_baseline.py --dataset-dir .\manual_dataset --output-root .\manual_baseline_output --lang ar --preprocessing-step enhanced --min-match-score 0.78 --y-tolerance 18 --continue-on-error
```

## Recommended OCR-005 Scope Only

Validated parsing and confidence-aware review status for result values, reference ranges, and units.
