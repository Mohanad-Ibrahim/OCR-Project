# OCR-006.1 Alignment Guide

OCR-006.1 stabilizes row reconstruction after multi-row OCR tokens are excluded from trusted fields.

## Root Cause

The earlier row builder started from physical OCR lines. When a low-quality result token was detected as multi-row and removed, rows that only had a test name plus unit/range evidence could lose their structured identity. Detached field-only lines could then be interpreted relative to the surviving row list, which allowed apparent upward shifts.

The fix is to make test-name geometry the row identity source before structured fields are assigned.

## Anchored Row Identity

Every meaningful non-structural test-name line becomes a row anchor:

- `anchor_id`
- source line id
- raw test name
- test-name bbox
- anchor center y
- row band
- assigned source token ids
- multi-row evidence ids

Registry normalization may label the row later, but it does not decide anchor identity.

## Row Bands

Anchors are sorted top-to-bottom by `anchor_center_y`.

For each anchor:

- Middle boundaries use the midpoint between neighboring anchor centers.
- First and last boundaries use robust median row spacing.
- A small proportional tolerance is added to avoid boundary jitter.
- Large spacing outliers are ignored for median spacing estimation.

Rows remain ordered by anchor geometry, not by result-token count.

## Field Assignment

Normal-height result, unit, range, and flag tokens are assigned to at most one anchored row.

Tie-break order:

1. Largest vertical overlap ratio with the row band.
2. Token center inside the row band.
3. Shortest distance to anchor center.
4. Stable anchor order.

This prevents a removed token from shifting later fields into an earlier surviving row.

## Multi-Row Tokens

OCR-006 multi-row detection remains active. A multi-row token:

- is not trusted-assigned to a single row
- remains in raw source evidence
- is attached to every intersected anchor
- adds `multi_row_token_detected`
- adds `field_alignment_suspected`
- makes affected rows `needs_review`

No unreadable result is guessed, split, corrected, or moved.

## Partial Rows

An anchored row is retained when it has a meaningful test name plus at least one supporting field or multi-row evidence.

Missing results remain missing and become `needs_review`. Headings, comments, footers, punctuation-only rows, and noise remain rejected.

## Diagnostics

Rows may include `merge_metadata.alignment`:

```json
{
  "anchor_id": "anchor_005_line_12",
  "anchor_center_y": 595.5,
  "row_band": {
    "top": 573.75,
    "bottom": 618.75
  },
  "assigned_source_token_ids": [],
  "unassigned_multi_row_token_ids": [],
  "source_line_ids": [12],
  "status": "partial"
}
```

The pipeline also exposes `row_alignment_summary` as an optional document-level diagnostic.

## Expected cbc_03 Behavior

In fixed `warped` runtime, Eosinophils and Monocytes should retain their own result/range tokens. Basophils, Hematocrit, MCV, MCH, MCHC, and Platelets should remain independent rows even when result-column tokens `82` and `N` are excluded as multi-row evidence.

The ticket does not require recovering unreadable result values.

## Compatibility

This applies to fixed and adaptive preprocessing because it runs after OCR tokens and header columns are available. It does not change OCR execution, preprocessing images, PDF ingestion, API behavior, registry semantics, KBS, or Arabic/RTL reconstruction.
