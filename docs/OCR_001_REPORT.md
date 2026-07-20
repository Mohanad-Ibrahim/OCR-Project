# OCR_001_REPORT

## Status

`PARTIAL`

Reason:

- The static audit and documentation work are complete.
- Runtime success is unverified because this ticket explicitly forbids claiming execution success without concrete local evidence.

## Files Created

- `docs/CURRENT_SYSTEM_AUDIT.md`
- `docs/CURRENT_PIPELINE_ARCHITECTURE.md`
- `docs/DEFECT_AND_RISK_REGISTER.md`
- `docs/MANUAL_VERIFICATION_GUIDE.md`
- `docs/MANUAL_VERIFICATION_RESULT_TEMPLATE.md`
- `docs/OCR_001_REPORT.md`

## Current Architecture Summary

- `main.py` is the interactive CLI entry point. It creates one OCR engine, repeatedly asks for an input path and preprocessing choice, and delegates all work to `run_pipeline()`.
- `pipeline.py` is the central orchestrator. It detects input type, preprocesses images, loads OCR tokens from images or PDFs, detects one global header row, builds rows, postprocesses them, exports JSON and HTML, and draws image overlays for image inputs.
- `api.py` wraps the same pipeline behind FastAPI, writes uploads to `uploads/`, writes outputs to the shared directory `table_row_building_output1/`, and then converts OCR rows into a KBS-specific payload using an external `tests.json` file located outside this repository.
- `generateTests.py` is a separate utility script for generating synthetic English and Arabic image/PDF samples with distortion; it is not used by the main pipeline automatically.

## Most Critical Confirmed Defects

- `input/pdf_loader.py` mixes PDF-unit coordinates with 300-DPI rendered-image coordinates and offsets multi-page scanned PDFs with incompatible units. This is a core correctness issue for scanned and mixed PDFs.
- `api.py` plus `pipeline.py` write every API result into one shared output directory with fixed filenames, so requests can overwrite each other and expose prior report artifacts.
- `api.py` retains uploaded medical files and generated artifacts on disk with no cleanup policy.
- `postprocessing/validators.py` currently treats every reference range as valid.
- `layout/line_reconstructor.py` is not RTL-aware and may reconstruct Arabic multi-token lines in the wrong order.

See `docs/DEFECT_AND_RISK_REGISTER.md` for the full finding set.

## Important Unverified Runtime Risks

- Whether PaddleOCR imports and model loading actually succeed in `env11`
- Whether GPU / CUDA is available and correctly matched to the installed Paddle build
- Whether the external KBS file exists at `../medical_expert_system/knowledge_base/tests.json`
- Whether the shared API OCR engine behaves safely under concurrent requests
- Whether the current PaddleOCR version follows the expected `predict()` or legacy `ocr()` output format

## Existing Test Coverage

- No automated tests were found.
- No unit tests were found.
- No integration tests were found.
- No API tests were found.
- No PDF tests were found.
- No Arabic / RTL tests were found.
- No regression dataset or ground-truth fixtures were found.

## Environment Limitations

- The audit environment did not verify the user's active Conda environment `env11`.
- No package installation or upgrade was performed.
- No source code behavior was changed.
- No OCR models were downloaded intentionally.
- No claim of successful local execution is made in this report.

## Commands The User Must Run Manually

Run the commands documented in:

- `docs/MANUAL_VERIFICATION_GUIDE.md`

At minimum, the user should execute:

1. Environment activation and Python path verification
2. Package presence checks
3. Paddle runtime checks
4. Safe project import sweep
5. CLI smoke test with `example.jpg`
6. API startup and image upload smoke test

## What Results The User Should Send Back

Send back:

- the completed `docs/MANUAL_VERIFICATION_RESULT_TEMPLATE.md`
- CLI console output
- API console output
- full traceback text on any failure
- directory listings of generated output files
- screenshots of incorrect overlays or JSON/HTML outputs if available

## Confirmation Statements

- Application source files were **not** modified in this ticket.
- Dependencies were **not** installed, removed, upgraded, or changed in this ticket.
- No Conda environment changes were made in this ticket.
- No fixes were implemented in this ticket.

## Recommended Scope For OCR-002 Only

Recommended next-ticket scope, in priority order:

1. Normalize PDF coordinate systems and redesign multi-page PDF handling.
2. Isolate API outputs and uploads per request, including cleanup rules.
3. Complete and pin dependency declarations for CLI, API, PDF, and synthetic-data tooling.
4. Implement real reference-range validation and structured parsing.
5. Add RTL-aware line reconstruction plus multi-line row merging.
6. Add regression fixtures and automated tests for image, PDF, API, Arabic, and repeated-header cases.

Stop after OCR-001. No implementation work is included here.
