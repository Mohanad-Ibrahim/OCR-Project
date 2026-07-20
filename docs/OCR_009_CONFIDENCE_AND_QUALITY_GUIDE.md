# OCR-009 Confidence And Quality Guide

## Scope

OCR-009 adds deterministic confidence calibration, field/row/page/document quality scoring, review prioritization, review queue output, and safe RTL comparator normalization. It does not diagnose disease, infer treatment, train OCR, alter preprocessing, change PDF orchestration architecture, or modify datasets.

## Terminology

- `source_confidence`: raw OCR token confidence. It remains `null` for native PDF text.
- `structural_confidence`: confidence from geometry, row alignment, column ownership, and assignment evidence.
- `semantic_confidence`: confidence from registry normalization, parsing, unit validity, and reference-range validity.
- `calibrated_confidence`: deterministic combination of source, structural, and semantic confidence.
- `quality_score`: row/page/document completeness and consistency score.
- `review_priority`: stable 0-100 ordering for human review.

Existing raw confidence fields remain available for backward compatibility.

## Reason Codes And Severity

Reason codes are centralized in `quality/reason_codes.py`. Each reason has:

- stable code
- category
- default severity
- human-readable description
- confidence impact flag
- review-priority impact flag

Severity levels are deterministic:

- `info`
- `low`
- `medium`
- `high`
- `critical`

Examples include `native_pdf_no_ocr_confidence`, `source_confidence_low`, `field_assignment_ambiguous`, `missing_result`, `test_name_fuzzy`, `unit_unknown`, `reference_range_unparseable`, `page_failed`, and `document_has_no_rows`.

## Source Calibration

OCR confidence is clamped to `[0, 1]`, malformed values are handled safely, and multi-token fields preserve:

- `raw_min`
- `raw_mean`
- `raw_median`
- `token_count`
- `calibrated_source`

The policy is deterministic and conservative. The minimum token confidence is the primary source signal, so a weak critical token can reduce field quality.

Native PDF text uses `availability: source_not_applicable` and reason `native_pdf_no_ocr_confidence`. Null native source confidence is not converted to `1.0`.

## Field Confidence

Field confidence is calculated separately for:

- `test_name`
- `result_value`
- `unit`
- `reference_range`
- `flag`

OCR fields combine source, structural, and semantic evidence. Native PDF fields combine structural and semantic evidence only.

Field confidence is exported under `validation.field_confidence` and each parsed field receives `confidence_detail` where applicable.

## Source-Specific Policies

Native PDF:

- source confidence remains `null`
- structural and semantic confidence still matter
- exact native rows may score highly
- malformed native rows can score poorly

Scanned PDF:

- OCR token confidence is calibrated normally
- `source_type: ocr_rasterized_pdf` remains intact
- a structurally successful scanned document may still require review if OCR confidence or validation evidence is weak

## Row Quality

Each row receives `validation.row_quality`:

```json
{
  "score": 0.91,
  "grade": "excellent",
  "review_required": false,
  "review_priority": 8,
  "highest_severity": "info",
  "recommended_review_status": "accepted_with_notes",
  "reasons": []
}
```

Grades are `excellent`, `good`, `fair`, `poor`, and `unusable`. Missing result, unmatched test name, ambiguous assignment, fuzzy name matching, malformed range, and unknown unit are all explainable reason evidence.

Existing `review_status` is preserved; OCR-009 adds `recommended_review_status` instead of replacing historical behavior.

## Page And Document Quality

PDF pages receive `page_quality`. Empty/non-table pages use `state: not_applicable` and are not treated as failed medical tables.

Documents receive `document_quality`. Document scoring considers rows, pages, failed pages, review-row ratio, source mixture, and critical issues. A critical issue can cap quality and force review even when average row scores are high.

## Review Queue

`review_queue` is deterministic and sorted by:

1. highest severity
2. priority
3. page number
4. row order
5. row ID

Scopes are `document`, `page`, and `row`. Field issues are consolidated into row items where practical.

## RTL Comparator Normalization

Unambiguous visual RTL comparator forms are normalized only in RTL or mixed context:

- `140>` becomes `< 140`
- `60<` becomes `> 60`

Raw text is preserved. The reason code `rtl_comparator_normalized` is emitted. Ambiguous expressions such as `10<20`, `>5<10`, and `140>>` remain unchanged.

## JSON And HTML

JSON output gains:

- row `field_confidence`
- row `row_quality`
- PDF `page_quality`
- document `document_quality`
- `review_queue`

HTML output gains a small quality summary, page quality labels for PDFs, row quality grade, review priority, and reason codes as text. RTL display behavior remains intact.

## Limitations

- This is deterministic rule-based scoring, not statistical calibration.
- No clinical high/low interpretation is added.
- Confidence quality does not correct OCR recognition.
- Native PDF text quality still depends on embedded text and geometry.
- Runtime OCR verification is left to manual runs.
