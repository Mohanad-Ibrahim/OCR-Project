# OCR-006 Adaptive Preprocessing Guide

OCR-006 adds an optional adaptive preprocessing mode for low-quality image recovery.

## CLI Usage

Use `auto` as the preprocessing step:

```powershell
python scripts\run_manual_baseline.py --dataset-dir .\manual_dataset --output-root .\manual_baseline_output --lang ar --preprocessing-step auto --min-match-score 0.78 --y-tolerance 18 --continue-on-error
```

Fixed preprocessing remains supported. Existing values such as `enhanced`, `gray`, `shadow_removed`, `adaptive`, `otsu`, and `sharpened` continue to run one selected image only.

## Candidate Images

Adaptive mode evaluates candidates sequentially with one shared OCR engine:

- `original`
- `resized_color`
- `gray`
- `shadow_removed`
- `contrast_enhanced`
- `adaptive_threshold`
- `otsu_threshold`
- `sharpened`

Duplicate candidate images are skipped by SHA-256 file hash. A failed candidate is recorded and excluded without stopping the remaining candidates. If every candidate fails, the run fails explicitly.

Runtime cost increases roughly with the number of non-duplicate successful candidates because each candidate requires its own OCR pass. Execution is sequential by default; OCR-006 does not add parallel PaddleOCR calls.

## Selection Policy

Candidate scoring is structural and deterministic. It rewards header detection, structured rows, parseable results, valid ranges, and plausible units. It penalizes needs-review rows, rejected rows, multi-row tokens, critically low confidence fields, malformed fields, and field-alignment warnings.

Tie-breaking order is:

1. Higher score.
2. More structured rows.
3. Fewer multi-row tokens.
4. Fewer critical-confidence fields.
5. Earlier configured candidate order.

## Diagnostics

Adaptive runs write:

```text
adaptive_preprocessing_report.json
```

The normal result JSON also includes `document_processing` with preprocessing mode, selected candidate, selection reason, and the candidate report path.

Rows affected by tall multi-row OCR tokens include `multi_row_evidence` and `alignment_warnings` in validation source evidence. These diagnostics do not alter OCR text.

OCR-005 warning codes remain unchanged. OCR-006 adds `multi_row_token_detected` and reuses `field_alignment_suspected` when oversized tokens make assignment unsafe.
