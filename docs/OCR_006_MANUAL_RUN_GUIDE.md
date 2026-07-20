# OCR-006 Manual Run Guide

OCR-006 is enabled manually by selecting adaptive preprocessing:

```powershell
python scripts\run_manual_baseline.py --dataset-dir .\manual_dataset --output-root .\manual_baseline_output --lang ar --preprocessing-step auto --min-match-score 0.78 --y-tolerance 18 --continue-on-error
```

Review these outputs for each document:

- `table_rows_result.json`
- `table_rows_result.html`
- `ocr_tokens.json`
- `adaptive_preprocessing_report.json`
- `HUMAN_REVIEW.md`

Expected JSON additions:

- `document_processing.preprocessing_mode` is `adaptive`.
- `document_processing.selected_candidate` identifies the selected candidate image.
- `document_processing.selection_reason` explains deterministic selection.
- `document_processing.candidate_report_path` points to `adaptive_preprocessing_report.json`.
- Row validation `source_evidence.multi_row_evidence` records tall tokens that were not trusted-assigned to one row.
- Row validation `source_evidence.alignment_warnings` records alignment warnings propagated to review reasons.

Fixed mode remains unchanged. Use the previous explicit preprocessing step value instead of `auto` when a single deterministic image variant is required.
