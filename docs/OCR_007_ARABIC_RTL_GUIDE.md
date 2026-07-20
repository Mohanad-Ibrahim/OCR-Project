# OCR-007 Arabic/RTL Guide

OCR-007 adds deterministic Arabic and mixed-script table reconstruction after OCR token extraction.

## Scope

The change is post-OCR only. It does not modify OCR engine behavior, preprocessing, PDF loading, scoring, API behavior, or frontend behavior.

## Script And Direction Detection

Logical order is the stored reading order of the text. Visual order is how a browser or terminal paints bidirectional text. Core OCR reconstruction stores logical Unicode and must not manually reverse Arabic strings to make terminal output look right.

`layout/text_direction.py` provides Unicode-aware helpers for:

- Arabic, Latin, numeric, neutral, and mixed-script classification.
- Dominant direction: `rtl`, `ltr`, `neutral`, or `mixed`.
- Arabic blocks including Arabic presentation forms.
- Arabic-Indic and Persian digit normalization for parsing.
- Conservative punctuation spacing for display normalization.

Raw OCR token text is preserved. Digits are normalized only in parsing/normalization fields such as `normalized_text` and parsed numeric values.

## Logical Token Ordering

Lines and row cells are reconstructed from token geometry:

- LTR text is ordered by increasing x.
- RTL Arabic text is ordered by decreasing x.
- Numeric/result/unit/reference/flag cells remain left-to-right by x so numbers, ranges, and abbreviations are not reversed.
- Characters inside a token are never reversed.

Mixed-script cells preserve Latin abbreviations and numeric tokens as atomic OCR tokens.

Examples such as `HbA1c`, `WBC`, and `C-Peptide` remain unchanged inside their OCR token text.

## Headers

Column header aliases now include Arabic labels for test name, result, reference range, unit, and flag/status. Header detection still assigns semantic columns by matched header text and x geometry, so `test_name` can be rightmost in RTL tables.

Header diagnostics include direction metadata and visual column order in both LTR and RTL views.

## Rows

Arabic test names can be reconstructed from multiple tokens and can participate in existing continuation merging. Structural Arabic headings and comments are rejected as non-result rows.

## Registry

The medical registry includes Arabic aliases for common CBC entries and a small diabetes panel:

- Hemoglobin, RBC, Hematocrit, MCV, MCH, MCHC, RDW-CV, WBC, neutrophils, lymphocytes, platelets.
- Fasting Blood Sugar, Random Blood Sugar, Glycated Hemoglobin, C-Peptide.

Aliases are validated by the existing registry validator and do not introduce conflicts.

## Units And Ranges

Arabic unit aliases are mapped only when unambiguous, such as `ملغ/دل` to `mg/dL`, `غ/دل` to `g/dL`, `فمتولتر` to `fL`, and `بيكوغرام` to `pg`. Unknown plausible Arabic units remain raw and are reviewed by existing validation policy.

Arabic ranges support deterministic forms such as Arabic/Persian digits, `إلى`, `من ... إلى`, `أقل من`, `أكبر من`, `≤`, and `≥`. Raw range text remains available.

## Output

JSON row output includes optional direction diagnostics:

- `language`
- `direction`
- `mixed_script`

HTML output is UTF-8 and includes `dir` attributes for rows and cells to display Arabic and mixed-script text correctly.

## Diagnostics

The pipeline exposes optional `text_direction_summary`, `table_direction`, and `visual_column_order` metadata. Rows expose language, direction, and mixed-script metadata through JSON and `merge_metadata.text_direction`.

## Limitations

OCR-007 does not repair missing or incorrectly recognized OCR tokens, does not perform Arabic translation of unknown names, does not infer diagnoses, and does not interpret medical meaning from reference ranges.
