# CLEANUP-001 Implementation Report

## Status

PASS.

## Files Created

- `.gitignore`
- `scripts/check_git_readiness.py`
- `tests/unit/test_cleanup001_git_readiness.py`
- `docs/CLEANUP_001_IMPLEMENTATION_REPORT.md`

## Files Modified

- `.env.example`
- `README.md`
- `adaptive_preprocessing.py`
- `config/settings.py`
- `evaluation/reporting.py`
- `input/pdf_loader.py`
- `pipeline.py`
- `preprocessing.py`
- `runtime_api_test_pack/README.md`
- `runtime_pdf_test_pack/README.md`
- `scripts/run_manual_baseline.py`
- `docs/API_003_MANUAL_RUNTIME_GUIDE.md`
- `docs/DEVELOPER_CUSTOMIZATION_GUIDE.md`
- `docs/INTEGRATION_CHECKLIST.md`
- `docs/PROJECT_HANDOFF_GUIDE.md`

## Files Deleted

Repository-owned image/generated artifacts were removed from:

- `generated_lab_dataset/`
- `generated_lab_dataset_small/`
- `manual_dataset/inputs/`
- `runtime_pdf_test_pack/generated_inputs/`
- `runtime_pdf_test_pack/generated_outputs/`
- `table_row_building_output1/`
- `uploads/`
- `output_steps/`
- `example.jpg`
- `images.jpg`
- Python cache folders
- `.pytest_cache/`
- `.idea/`

## Image-Writing Audit

- `preprocessing.py` previously saved one PNG per preprocessing step.
- `pipeline.py` previously saved annotated column/row PNGs for image inputs.
- `input/pdf_loader.py` writes rasterized PDF page images because OCR requires file paths.
- `adaptive_preprocessing.py` previously depended on persisted preprocessing-step PNGs.
- Runtime pack generators intentionally create local PDFs/images under ignored generated folders.
- Unit tests create images under `tmp_path`.

## Intermediate-Image Policy

Default behavior now keeps preprocessing stages in memory. Only a final OCR working image is written when a library path is required, and it is deleted after OCR completes.

## Temporary-Image Behavior

Image OCR fixed preprocessing writes one `working_images/preprocessed_for_ocr.png` per run and removes it after token loading. PDF OCR renders page images and removes rendered/preprocessed working images after OCR. API request workspaces remain temporary and cleaned by the API service.

## Debug-Image Policy

`SAVE_DEBUG_IMAGES=false` is the default in `.env.example` and `AppSettings`. Debug images are saved only when this local-only flag is explicitly enabled. Debug output folders are ignored by Git and are not exposed in default API responses.

## Image Files Removed

All repository-present `.png`, `.jpg`, and `.jpeg` files were removed. No image files remain present under the repository after cleanup validation.

## Generated Outputs Removed

Generated OCR outputs, runtime pack outputs, generated dataset images, upload artifacts, preprocessing outputs, and cache folders were removed.

## Runtime-Pack Cleanup

Runtime pack source scripts and README files remain. Generated inputs/outputs are ignored and regenerated locally by the pack scripts.

## Test-Fixture Migration

New cleanup tests create images programmatically under `tmp_path`. Existing API/PDF tests already used in-memory or temporary image/PDF fixtures and did not require committed image files.

## .gitignore Categories

The root `.gitignore` covers Python caches/build outputs, virtual environments, test/coverage caches, tool caches, IDE/OS files, local env/secrets, logs, temp files, OCR/runtime outputs, generated datasets, image formats, generated OCR exports, model caches, and notebooks. It keeps `.env.example`, `artifacts/openapi.json`, config JSON, response-profile JSON, and medical registry JSON available.

## Git Readiness Script

`scripts/check_git_readiness.py` scans inside the repository without initializing OCR. It reports required files, images, generated outputs, Python caches, environments, env/secrets, model caches, large files, broken documentation links, tracked present images, and tracked deleted images that need manual Git review.

## Documentation Updates

README, handoff, customization, integration checklist, API runtime guide, and runtime pack READMEs document image artifact policy, ignored generated folders, GitHub preparation, and safe manual untracking commands.

## Tests Performed

Commands:

```powershell
python -m pytest tests\unit\test_cleanup001_git_readiness.py -q
python -m pytest tests\unit -q
python scripts\validate_medical_registry.py
python scripts\export_openapi.py --check
python scripts\check_api_runtime.py
python -m py_compile adaptive_preprocessing.py config\settings.py evaluation\reporting.py input\pdf_loader.py pipeline.py preprocessing.py scripts\check_git_readiness.py scripts\run_manual_baseline.py tests\unit\test_cleanup001_git_readiness.py
python scripts\check_git_readiness.py
```

Results:

- Focused cleanup tests: `21 passed in 2.71s`.
- Full unit suite: `470 passed, 7 skipped in 40.32s`.
- Registry validation: `schema_version: 1.0`, `enabled_test_count: 40`, `alias_count: 273`, `compact_alias_count: 255`, `conflicts: none`.
- OpenAPI check: `OpenAPI schema is current: artifacts\openapi.json`.
- API runtime check: `API runtime check: PASS`.
- Py compile: passed.
- Git readiness: PASS.

## Tests Not Performed

Live PaddleOCR, long-running API server, runtime OCR packs, the full generated dataset, package installation, Git mutation commands, Docker, deployment, frontend, KBS, diagnosis, database, authentication, and queues were not performed.

## Backward Compatibility

API response shape, automatic bilingual behavior, response profiles, normalization, PDF orchestration semantics, quality scoring, medical rules, and review behavior were preserved. Debug image files are now opt-in instead of default.

## Known Limitations

If ignored artifacts were previously tracked, `.gitignore` alone does not untrack them. Review `git status --short` and use the documented `git rm -r --cached .` / `git add .` flow manually before committing.

## Manual Git Untracking Still Required

The cleanup does not run `git rm`, `git add`, `git commit`, or `git push`. Deleted tracked artifacts will appear in Git status until reviewed and staged by the user.

Tracked deleted images requiring manual Git review:

- `example.jpg`
- `manual_dataset/inputs/cbc_01.png`
- `manual_dataset/inputs/cbc_02.png`
- `manual_dataset/inputs/cbc_03.png`
- `manual_dataset/inputs/cbc_04.jpeg`
- `manual_dataset/inputs/renal_01.png`
- `table_row_building_output1/annotated_columns.png`
- `table_row_building_output1/annotated_columns_and_rows.png`
- `table_row_building_output1/annotated_rows.png`

## Unchanged Components

OCR logic, API response contract, preprocessing algorithms, PDF orchestration behavior, normalization, quality scoring, diagnosis, KBS, frontend, database, authentication, queues, Docker, and deployment were not expanded or redesigned.
