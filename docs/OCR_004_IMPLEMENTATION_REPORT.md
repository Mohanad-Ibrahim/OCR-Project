# OCR-004 Implementation Report

## Status

PASS

## Files Created

- `docs/OCR_004_MANUAL_RUN_GUIDE.md`
- `docs/OCR_004_IMPLEMENTATION_REPORT.md`
- `tests/unit/test_ocr004_continuation_merging.py`

## Files Modified

- `core/models.py`
- `layout/row_builder.py`
- `pipeline.py`
- `exporters/json_exporter.py`
- `postprocessing/row_postprocessor.py`
- `evaluation/reporting.py`
- `medical_registry/tests.v1.json`

## Current Row Architecture Found

- OCR tokens are grouped into `OCRLine` objects in `layout/line_reconstructor.py` using y-center tolerance.
- Header columns are detected in `layout/header_detector.py`; column boundaries are estimated from header x-centers.
- Physical lines become `RawTableRow` instances in `layout/row_builder.py`.
- Before OCR-004, `build_table_rows(...)` created a row only when `test_name` plus at least one structured field existed.
- Name-only continuation lines such as `CONCENTRATION)` and `WIDTH)` were ignored before postprocessing.
- Coordinates available: line bbox, token bbox, token cx/cy, line cy.
- Confidence available: token confidence and line average confidence.
- Empty fields are represented as `None`.
- Lines below data rows were previously either emitted as rows only if structured fields existed or ignored.

## Continuation Classifier Implemented

Added explicit intermediate `TableLineCandidate` with:

- physical line index
- optional page/table indexes
- raw text
- raw cells
- bounding box
- y top/bottom/center
- confidence
- source token references
- row role
- candidate kind
- merge metadata

Candidate kinds include:

- `complete_data_row`
- `name_only_continuation_candidate`
- `field_only_continuation_candidate`
- `section_heading`
- `comment`
- `narrative`
- `noise`
- `unresolved_line`

## Merge Rules Implemented

A name-only line is merged only when:

- it immediately follows an already accepted data row
- the previous row has structured data
- the candidate has no result, range, unit, or flag
- it is vertically close, including limited bbox overlap seen in runtime OCR
- it remains on the same page/table when those indexes are available
- it has meaningful alphabetic text
- it is not punctuation-only
- it is not a section heading or split-heading fragment
- it is not comment, narrative, or footer text
- it is not a known complete standalone medical test
- the text is assigned to the test-name column

The merge modifies only the raw test-name field. Result value, reference range, unit, and flag remain unchanged.

## Metadata Preserved

Each output row now carries `merge_metadata`, including:

- `was_merged`
- `merged_line_count`
- `merged_line_indices`
- `original_line_texts`
- `merge_reason`
- `merge_confidence`
- `deterministic_rule_id`
- `combined_confidence_method`

The pipeline output also includes `row_reconstruction` metadata:

- physical line count
- final logical row count
- merged row count
- consumed continuation line count
- rejected continuation candidates
- ambiguous continuation candidates
- merge details

`HUMAN_REVIEW.md` generation now displays row reconstruction counts and merged logical rows when metadata is present.

## Registry Integration

Medical-name normalization still uses the OCR-003.1 registry. OCR-004 added complete merged aliases to registry data only:

- `MCHC(MEAN CELL HB CONCENTRATION)`
- `RDW(RED CELL DISTRIBUTION WIDTH)`

No Python normalization special cases were added for MCHC or RDW.

Current registry validation counts:

- schema version: `1.0`
- enabled tests: `33`
- exact aliases: `184`
- compact aliases: `164`

## Tests Added

Added deterministic tests for:

- MCHC two-line merge.
- RDW two-line merge.
- three-line test-name merge.
- harmless whitespace and parentheses.
- result/unit/range/flag preservation.
- combined source token references.
- combined bounding boxes.
- complete adjacent rows not merging.
- section/comment/narrative/footer/noise not merging.
- large y-gap blocking merge.
- different column alignment blocking merge.
- page boundary blocking merge.
- table boundary blocking merge.
- legitimate rows with missing unit or range not being treated as continuation.
- split section headings remaining rejected.
- registry integration after merging.
- cbc_01 and cbc_02 baseline fixture expectations using existing extracted physical line structures.

## Test Results

Static validation:

```powershell
python -m py_compile core\models.py layout\row_builder.py pipeline.py exporters\json_exporter.py postprocessing\row_postprocessor.py evaluation\reporting.py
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

Result: PASS, 96 passed

Runtime OCR was not executed for OCR-004.

## Expected Baseline Improvements

For `cbc_01`:

- extracted medical rows should be `14`
- MCHC should be one logical row
- RDW should be one logical row
- `CONCENTRATION)` should not be a separate row
- `WIDTH)` should not be a separate row
- `MORPHOLOGICAL EVALUATION` should remain rejected
- result values should remain associated with their original primary rows

For `cbc_02`:

- split section headings should remain rejected
- extracted medical rows should remain `16`
- `Comments` should remain rejected
- absolute differential rows should remain absolute-count rows

## Known Limitations

- OCR-004 handles conservative test-name continuations only.
- Field-only continuation reconstruction is recorded as ambiguous but not merged.
- Above-row continuation is not broadly implemented because the available baseline defect is below-row continuation.
- No low-quality OCR correction was attempted.
- No paragraph/narrative reconstruction was added.

## Exact Manual Commands

Unit tests:

```powershell
C:\Users\Mohanad\.conda\envs\env311\python.exe -m pytest tests\unit -q
```

Registry validation:

```powershell
C:\Users\Mohanad\.conda\envs\env311\python.exe scripts\validate_medical_registry.py
```

Manual baseline:

```powershell
C:\Users\Mohanad\.conda\envs\env311\python.exe scripts\run_manual_baseline.py --dataset-dir .\manual_dataset --output-root .\manual_baseline_output --lang ar --preprocessing-step enhanced --min-match-score 0.78 --y-tolerance 18 --continue-on-error
```

## Scope Confirmation

OCR, preprocessing, PDF handling, Arabic/RTL handling, header alias expansion, multi-table detection, result-value parsing, reference-range parsing, unit normalization, API contract, upload lifecycle, database integration, KBS integration, diagnosis logic, and medical interpretation were unchanged.

## Recommended OCR-005 Scope Only

Validated parsing and confidence-aware review status for result values, reference ranges, and units.
