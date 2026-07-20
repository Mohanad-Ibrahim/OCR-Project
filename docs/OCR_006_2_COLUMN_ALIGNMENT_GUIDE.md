# OCR-006.2 Column Alignment Guide

OCR-006.2 fixes supporting-field ownership after OCR-006.1 anchored row recovery.

## Observed Shift

In low-quality `cbc_03`, test-name anchors were preserved, but unit and reference-range tokens sat consistently lower than the test-name baseline. Row bands centered only on test-name anchors could place supporting fields near the next row boundary, causing ranges to shift down and the last row to concatenate leftover ranges.

## Column Baseline Offsets

Row identity still comes from test-name anchors. For each supporting field column, the aligner estimates a robust vertical offset:

```text
field_offset = median(field_token_center_y - anchor_center_y)
```

Offsets are estimated separately for:

- `result_value`
- `unit`
- `reference_range`
- `flag`

## Calibration Eligibility

Calibration uses only conservative pairs:

- normal-height token
- confidence at or above the documented threshold
- non-punctuation/noise token
- token not already removed as multi-row evidence
- token has a plausible preceding test-name anchor
- offset is within a bounded fraction of row spacing

If a column has insufficient calibration evidence, its offset falls back to `0.0` and diagnostics mark `fallback_used: true`.

## Field-Specific Windows

For every anchor and field, the expected field center is:

```text
expected_field_center_y = anchor_center_y + estimated_column_offset
```

Field-specific windows are built from neighboring expected centers, not only from test-name centers. This keeps ownership geometric while accounting for column baselines.

## Assignment Tie-Break

Each normal field token is assigned to at most one row using:

1. Field-column membership.
2. Vertical overlap with the field-specific window.
3. Token center inside the window.
4. Distance to expected field center.
5. Stable anchor order.

Sequential row index is not used.

## Ambiguous Assignments

When two adjacent rows have nearly equal scores, the token is not trusted by either row. It is preserved as ambiguous evidence and affected rows receive:

- `ambiguous_row_assignment`
- `field_alignment_suspected`

## Noise Isolation

Tiny low-confidence punctuation fragments such as `-:.` are preserved as ignored noise evidence and excluded from trusted field text. Medically meaningful punctuation remains allowed, including comparators, signs, decimal points, percent units, and range dashes.

## Expected cbc_03 Mapping

Expected partial lower rows:

- Basophils: `%`, `0-1`
- Hematocrit: `vol%`, `40-50`
- MCV: `fL`, `78-92`
- MCH: `Pg`, `28-32`
- MCHC: `%`, `30-36`
- Platelets: `lakhs/cumm`, `1.5-4.5`

Multi-row `82` and `N` remain untrusted evidence. No missing result is guessed.

## Compatibility

This is layout-only post-OCR alignment. It does not change preprocessing, OCR runtime, adaptive scoring, PDF ingestion, Arabic/RTL reconstruction, API behavior, frontend behavior, registry semantics, KBS, or generated dataset behavior.
