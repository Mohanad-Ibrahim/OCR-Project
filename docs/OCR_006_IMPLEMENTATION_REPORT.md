# OCR-006 Implementation Report

## Scope

Implemented adaptive preprocessing selection and low-quality image recovery support. OCR-007 was not started.

Status: PARTIAL, because implementation and deterministic tests pass with the available Python pytest runner, but the requested conda pytest command cannot run in this environment because `pytest` is not installed in `env311`.

## Files Created

- `adaptive_preprocessing.py`
- `layout/multi_row_tokens.py`
- `tests/unit/test_ocr006_adaptive_preprocessing.py`
- `docs/OCR_006_ADAPTIVE_PREPROCESSING_GUIDE.md`
- `docs/OCR_006_MANUAL_RUN_GUIDE.md`
- `docs/OCR_006_IMPLEMENTATION_REPORT.md`

## Files Modified

- `pipeline.py`
- `layout/row_builder.py`
- `postprocessing/field_validation.py`

## Implementation

Adaptive mode is selected with `preprocessing_step == "auto"`. Fixed preprocessing behavior remains on the original path for all other preprocessing step values.

Adaptive candidate modes are `original`, `resized_color`, `gray`, `shadow_removed`, `contrast_enhanced`, `adaptive_threshold`, `otsu_threshold`, and `sharpened`. They are configurable through `AppSettings.adaptive_preprocessing_candidate_steps` and bounded by `AppSettings.adaptive_preprocessing_max_candidates`.

Adaptive candidates are generated from the existing preprocessing outputs and evaluated sequentially with the same OCR engine. Candidate images are skipped if their file hash duplicates an earlier candidate. Candidate failures are captured, marked disabled, and excluded from selection. If every candidate fails, the pipeline raises an explicit adaptive preprocessing failure.

Candidate scoring is deterministic and structural. It rewards header detection, reconstructed/structured rows, parseable results, valid ranges, and plausible units. It penalizes review rows, rejected rows, multi-row tokens, critically low confidence fields, malformed fields, and field alignment warnings. Ties are resolved by score, structured row count, fewer multi-row tokens, fewer critical fields, then configured candidate order.

Multi-row token safety estimates row height robustly, detects tall structured-field tokens that span multiple row centers, removes those tokens from trusted field assignment, and preserves the raw token as source evidence. Affected rows receive `multi_row_token_detected` and `field_alignment_suspected` without guessing, rewriting, deleting, or replacing OCR text evidence.

Partial rows with a meaningful test name and at least one supporting structured field continue to be preserved. Headings, comments, footers, and noise continue to be rejected by postprocessing.

Expected `cbc_03` behavior after a manual adaptive OCR run:

- Vertically oversized `SRNN` is preserved as multi-row source evidence and is not trusted-assigned as the MCHC result.
- Vertically oversized numeric-only `8` is preserved as multi-row source evidence and is not trusted-assigned as the MCHC unit.
- MCV, MCH, MCHC, and Platelets can survive as partial needs-review rows when meaningful supporting evidence is present.
- `1.54.5` remains raw and malformed if the Platelets row is reconstructed.
- No result value is guessed or medically corrected.

## Diagnostics

Adaptive runs write `adaptive_preprocessing_report.json`. The main JSON result includes optional `document_processing` metadata with preprocessing mode, selected candidate, selection reason, and candidate report path. Row validation source evidence includes optional `multi_row_evidence` and `alignment_warnings`.

## Validation

- Syntax validation passed for modified Python files.
- `python -m pytest tests\unit -q`: 155 passed.
- `C:\Users\Mohanad\.conda\envs\env311\python.exe scripts\validate_medical_registry.py`: passed with schema 1.0, 33 enabled tests, 184 aliases, 164 compact aliases, no conflicts.
- `C:\Users\Mohanad\.conda\envs\env311\python.exe -m pytest tests\unit -q`: not runnable because that environment does not have pytest installed.

Runtime OCR was not executed.

Backward compatibility:

- Fixed-step preprocessing remains supported.
- OCR-005 row validation JSON remains compatible; OCR-006 diagnostics are optional additions.
- PDF, Arabic/RTL, API, frontend, and KBS behavior were not modified.

Recommended OCR-007 scope only: Arabic and RTL-aware OCR line reconstruction, column interpretation, and bilingual laboratory reports.
