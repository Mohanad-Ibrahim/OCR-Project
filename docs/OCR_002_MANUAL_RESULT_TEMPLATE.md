# OCR_002_MANUAL_RESULT_TEMPLATE

Fill this after running the OCR-002 manual baseline.

```text
OCR-002 Manual Baseline Result

1. Run Information
- Run ID:
- Environment:
- Python version:
- PaddleOCR version:
- Runtime mode:
- Command:
- Batch success/failure:
- Output directory:
- Path to SUMMARY.md:
- Path to summary.json:

2. Per-Document Status
- renal_01:
  status:
  token_count:
  header_detected:
  expected_rows:
  extracted_rows:
  matched_rows:
  complete_row_exact_matches:
  runtime_error:

- cbc_01:
  status:
  token_count:
  header_detected:
  expected_rows:
  extracted_rows:
  matched_rows:
  complete_row_exact_matches:
  runtime_error:

- cbc_02:
  status:
  token_count:
  header_detected:
  expected_rows:
  extracted_rows:
  matched_rows:
  complete_row_exact_matches:
  runtime_error:

- cbc_03:
  status:
  token_count:
  header_detected:
  expected_rows:
  extracted_rows:
  matched_rows:
  complete_row_exact_matches:
  runtime_error:

3. Comparison Metrics
- test_name_exact_match_rate:
- result_value_exact_match_rate:
- unit_exact_match_rate:
- reference_range_exact_match_rate:
- complete_row_exact_match_rate:
- expected_row_recall:
- unexpected_row_count:

4. Visual Review Notes
- Preprocessing improved readability:
- Header detection correct:
- Column boundaries aligned:
- Annotated screenshots available:

5. Error Categories Observed
- Incorrect test names:
- Incorrect result values:
- Incorrect units:
- Incorrect reference ranges:
- Split multi-line rows:
- Section headings treated as rows:
- Watermark-generated false tokens:
- Narrative/comment text treated as rows:
- Result values shifted to wrong row:
- Units shifted to wrong row:
- Reference ranges shifted to wrong row:

6. Runtime Errors
- renal_01 runtime_error.txt:
- cbc_01 runtime_error.txt:
- cbc_02 runtime_error.txt:
- cbc_03 runtime_error.txt:

7. Files To Review
- renal_01 HUMAN_REVIEW.md:
- cbc_01 HUMAN_REVIEW.md:
- cbc_02 HUMAN_REVIEW.md:
- cbc_03 HUMAN_REVIEW.md:

8. Additional Notes
- Notes:
```
