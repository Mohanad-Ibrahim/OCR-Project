# OCR-009 Implementation Report

## Status

PASS.

## Files Created

- `quality/__init__.py`
- `quality/config.py`
- `quality/reason_codes.py`
- `quality/scoring.py`
- `quality/review_queue.py`
- `tests/unit/test_ocr009_quality_scoring.py`
- `docs/OCR_009_CONFIDENCE_AND_QUALITY_GUIDE.md`
- `docs/OCR_009_IMPLEMENTATION_REPORT.md`
- `docs/OCR_009_MANUAL_RUNTIME_GUIDE.md`

## Files Modified

- `postprocessing/field_validation.py`
- `pipeline.py`
- `exporters/json_exporter.py`
- `exporters/html_exporter.py`
- `runtime_pdf_test_pack/run_pdf_test_pack.py`

## Confidence Audit Findings

- OCR token confidence is stored on `OCRToken.confidence`.
- Line confidence is represented as `OCRLine.avg_confidence`.
- Field confidence previously used the minimum source token confidence per field.
- Merged rows aggregate available token confidence but did not expose calibrated confidence.
- Native PDF tokens correctly use `confidence=None`.
- Validation warnings and `review_status` were generated in `postprocessing.field_validation`.
- Low-confidence result warnings already existed, but there was no severity catalog.
- Structural alignment warnings affected row review but not a separate structural-confidence score.
- Page and document quality did not exist before OCR-009.
- Runtime pack summaries reported structural PASS/PARTIAL/FAIL but not quality.

## Implementation Summary

Terminology introduced:

- source confidence
- structural confidence
- semantic confidence
- calibrated confidence
- quality score
- review priority

Reason-code catalog:

- Centralized in `quality/reason_codes.py`.
- Includes source, structure, semantic, page, and document categories.
- Each reason includes severity, description, confidence impact, and review-priority impact.

Severity model:

- `info`, `low`, `medium`, `high`, `critical`.
- Priority and queue ordering use deterministic severity ranking.

OCR calibration policy:

- Source values are clamped to `[0, 1]`.
- Malformed confidence is treated as missing.
- Multi-token aggregation preserves min, mean, median, and token count.
- The minimum token confidence drives conservative calibration.

Native PDF policy:

- Source confidence remains `null`.
- Availability is `source_not_applicable`.
- Reason `native_pdf_no_ocr_confidence` is informational.
- Native rows can score excellent or poor depending on structural and semantic evidence.

Field-confidence policy:

- Each row gets confidence for `test_name`, `result_value`, `unit`, `reference_range`, and `flag`.
- OCR fields combine source, structure, and semantic evidence.
- Native fields combine structure and semantic evidence only.

Row-quality policy:

- Rows receive score, grade, review flag, priority, highest severity, reasons, and `recommended_review_status`.
- Existing `review_status` is preserved for backward compatibility.
- Missing result, ambiguous assignment, and fuzzy names cap row quality deterministically.

Page-quality policy:

- PDF pages receive `page_quality`.
- Failed pages are critical.
- Correctly empty pages are `not_applicable`, not failed.
- High review-row ratio lowers page quality.

Document-quality policy:

- Documents receive `document_quality`.
- Failed pages, no rows, high review-row ratio, mixed sources, and critical row reasons affect quality.
- Critical issues are not hidden by averages.

Review-priority policy:

- Numeric priority uses severity plus confidence/quality penalty.
- Missing result and ambiguous assignment have explicit high-priority floors.

Review queue behavior:

- `review_queue` includes document, page, and row items.
- Items are sorted by severity, priority, page number, row order, and row ID.
- Ranks are sequential and deterministic.

RTL comparator behavior:

- `140>` normalizes to `< 140` in RTL/mixed range context.
- `60<` normalizes to `> 60` in RTL/mixed result/range context.
- Raw text remains preserved.
- Ambiguous comparator expressions are unchanged.

JSON changes:

- Row JSON includes `field_confidence` and `row_quality`.
- Validation metadata includes field `confidence_detail`.
- PDF JSON includes `page_quality`, `document_quality`, and `review_queue`.
- Image JSON includes `document_quality` and `review_queue`.

HTML changes:

- Document quality summary is displayed.
- PDF page quality is shown in page rows.
- Row quality grade, score, review priority, and reason codes are displayed as text.
- RTL behavior remains unchanged.

Runtime-summary changes:

- Runtime PDF pack summary preserves structural labels.
- It additionally reports document quality grade/score, review item count, and highest-priority item.

## Validation

Commands:

```powershell
python -m pytest tests\unit\test_ocr009_quality_scoring.py -q
python -m pytest tests\unit -q
python scripts\validate_medical_registry.py
python -m py_compile quality\__init__.py quality\config.py quality\reason_codes.py quality\scoring.py quality\review_queue.py postprocessing\field_validation.py pipeline.py exporters\json_exporter.py exporters\html_exporter.py runtime_pdf_test_pack\run_pdf_test_pack.py tests\unit\test_ocr009_quality_scoring.py
```

Results:

- OCR-009 focused tests: 50 passed.
- Full unit suite: 380 passed.
- Registry validation: schema 1.0, 40 enabled tests, 273 aliases, 255 compact aliases, no conflicts.
- Syntax validation: passed.

## Tests Not Performed

Runtime PaddleOCR was not executed. The OCR-008 runtime PDF pack was not run. The 272-file generated dataset was not run. No packages were installed.

## Runtime Status

No runtime OCR was executed by Codex.

## Backward Compatibility

Existing OCR, preprocessing, image handling, PDF orchestration architecture, validation warnings, row reconstruction, API, dataset files, generated dataset behavior, and medical registry behavior remain compatible. Existing `review_status` values are preserved; OCR-009 adds quality and recommended review status alongside them.

## Known Limitations

- Calibration is deterministic and rule-based, not statistically trained.
- Quality scoring does not correct OCR text.
- No clinical high/low interpretation is added.
- Runtime confidence distributions should be reviewed after manual runs for future threshold tuning.

## Out Of Scope Confirmation

Diagnosis, KBS, frontend, API, database, authentication, OCR model training, preprocessing changes, PDF architecture changes, and generated dataset changes were not introduced.

## Recommended OCR-010 Scope Only

OCR-010 should define the expert-system input contract, verified-value handoff, and rule-engine boundary design. It must not implement diagnosis yet.
