# CURRENT_SYSTEM_AUDIT

## Scope

- Ticket: `OCR-001 - Static Project Audit and Manual Verification Plan`
- Audit type: static source-code audit only
- Runtime status: unverified
- Repository boundary: only files inside this repository were inspected
- Source code changes: none
- Dependency changes: none

## Evidence Rules Used In This Audit

- Confirmed facts come directly from repository files.
- Runtime behavior that depends on local packages, PaddleOCR models, GPU, CUDA, or external sibling repositories is marked as unverified.
- No claim in this document implies the project was executed successfully.

## Source-Oriented Repository Tree

Generated caches such as `.git`, `.idea`, `__pycache__`, and generated output payloads are intentionally excluded from the tree below.

```text
.
|-- adapters/
|   `-- kbs_adapter.py
|-- config/
|   |-- __init__.py
|   |-- column_aliases.py
|   `-- settings.py
|-- core/
|   |-- __init__.py
|   `-- models.py
|-- exporters/
|   |-- __init__.py
|   |-- html_exporter.py
|   `-- json_exporter.py
|-- input/
|   |-- document_loader.py
|   |-- file_detector.py
|   `-- pdf_loader.py
|-- io_utils/
|   |-- __init__.py
|   `-- image_io.py
|-- layout/
|   |-- __init__.py
|   |-- header_detector.py
|   |-- line_reconstructor.py
|   `-- row_builder.py
|-- ocr/
|   |-- __init__.py
|   `-- paddle_engine.py
|-- postprocessing/
|   |-- cell_classifier.py
|   |-- dictionaries.py
|   |-- normalizers.py
|   |-- row_postprocessor.py
|   `-- validators.py
|-- utils/
|   |-- __init__.py
|   |-- geometry.py
|   `-- text.py
|-- visualization/
|   |-- __init__.py
|   `-- drawer.py
|-- api.py
|-- example.jpg
|-- generateTests.py
|-- main.py
|-- pipeline.py
|-- preprocessing.py
|-- README.md
`-- requirements.txt
```

## Runtime And Generated Directories Present In The Repository

These directories exist in the repository root but are not part of the source-oriented tree:

| Path | Observed purpose | Current state |
| --- | --- | --- |
| `table_row_building_output1/` | Pipeline output directory used by CLI defaults and API defaults | Contains generated JSON, HTML, and annotated PNG files |
| `uploads/` | API upload staging directory | Present and currently empty |
| `output_steps/` | Ad hoc preprocessing output directory from `preprocessing.py` standalone usage | Present and currently empty |

## Entry Points And Module Inventory

| Category | File | Main functions / classes | Notes |
| --- | --- | --- | --- |
| CLI entry point | `main.py` | `parse_args`, `ask_image_path`, `ask_preprocessing_step`, `main` | Interactive CLI loop. No `--image` flag exists in current code. |
| API entry point | `api.py` | `app`, `extract`, `home`, `analyze_file` | FastAPI app with one upload endpoint. |
| Pipeline orchestrator | `pipeline.py` | `run_pipeline` | Central orchestration for OCR, layout, postprocessing, export, and image annotation. |
| Preprocessing | `preprocessing.py` | `find_document_contour`, `perspective_transform`, `remove_shadows`, `preprocess_document` | Image-only preprocessing pipeline. |
| OCR engine integration | `ocr/paddle_engine.py` | `create_paddle_engine`, `run_paddle_ocr`, token extractors | Supports modern `predict` and legacy `ocr` PaddleOCR APIs. |
| Image / PDF dispatch | `input/document_loader.py` | `load_document_as_tokens` | Chooses image OCR vs. PDF page handling. |
| File type detection | `input/file_detector.py` | `detect_file_type` | Supports image extensions and `.pdf`. |
| PDF handling | `input/pdf_loader.py` | `is_digital_pdf_page`, `render_pdf_page_to_image`, `extract_tokens_from_pdf_page`, `load_pdf_pages_as_tokens`, `offset_tokens_y` | Handles digital and scanned pages differently. |
| Data models | `core/models.py` | `OCRToken`, `OCRLine`, `ColumnMatch`, `RawTableRow` | Core dataclasses used across the pipeline. |
| Text normalization helpers | `utils/text.py` | `normalize_text`, `text_similarity` | Shared normalization and fuzzy similarity logic. |
| Geometry helpers | `utils/geometry.py` | `box_center`, `merge_boxes`, `avg_confidence` | Used across OCR, line grouping, and PDF extraction. |
| Header detection | `layout/header_detector.py` | alias matching, n-gram generation, scoring, boundary estimation | Finds a single best header line for the whole document. |
| Line reconstruction | `layout/line_reconstructor.py` | `group_tokens_into_lines` | Groups tokens by `cy` proximity. |
| Row reconstruction | `layout/row_builder.py` | `assign_token_to_column`, `build_row_from_line`, `build_table_rows` | Converts lines into table rows using column x-centers. |
| Postprocessing | `postprocessing/row_postprocessor.py` | `postprocess_row`, `postprocess_rows` | Applies normalization and validation after row building. |
| Medical dictionaries | `postprocessing/dictionaries.py` | `MEDICAL_TESTS_RAW`, `UNIT_DICTIONARY`, `LAB_TEST_DICTIONARY`, `LAB_TEST_METADATA` | Static English and Arabic test / unit dictionaries. |
| Validators | `postprocessing/validators.py` | result / unit / range / flag validators | Current range validator always returns `True`. |
| Cell classifier | `postprocessing/cell_classifier.py` | `classify_cell_text`, compatibility helpers | Imported by `layout/row_builder.py` but not actually used there. |
| JSON export | `exporters/json_exporter.py` | `token_to_dict`, `line_to_dict`, `prepare_detection_result_for_json`, `rows_to_json` | Serializes dataclasses and rows. |
| HTML export | `exporters/html_exporter.py` | `full_result_to_html_table` | Generates a simple HTML table result. |
| Visualization / debug | `visualization/drawer.py` | draw column and row overlays | Only used for image inputs, not final PDF annotations. |
| KBS adapter | `adapters/kbs_adapter.py` | alias indexing, numeric parsing, KBS payload mapping | API-only adapter to an external medical expert system. |
| Example input | `example.jpg` | N/A | Repository-shipped sample image. |
| Synthetic data generator | `generateTests.py` | report image / PDF generation, distortion utilities | Separate utility script, not called by the main OCR pipeline. |

## Current Configuration Surface

| File | Confirmed settings |
| --- | --- |
| `config/settings.py:4-16` | `AppSettings` fields: `image_path`, `output_dir`, `device`, `paddle_lang`, `min_match_score`, `y_tolerance`, `draw_column_bounds`, `draw_row_boxes`, `use_preprocessing`, `preprocessing_step` |
| `main.py:25-31` | CLI flags expose output dir, device, language, header match score, line-grouping tolerance, and visualization toggles |
| `api.py:50-64` | API hardcodes CPU, Arabic, shared output dir, and eager OCR engine initialization |

## Dependency And Environment Audit

### Dependency files present

- `requirements.txt`
- No `environment.yml`
- No `pyproject.toml`
- No `setup.py`
- No `Pipfile`
- No Conda environment file

### Imports Versus Declared Requirements

| Capability | Imported in source | Declared in `requirements.txt` | Status inferred from repo |
| --- | --- | --- | --- |
| `numpy` | Yes | Yes | Declared |
| `opencv-python` / `cv2` | Yes | Yes | Declared |
| `paddleocr` | Yes | Yes | Declared |
| `paddlepaddle` | Yes, indirectly through runtime import in `paddleocr` usage | Yes | Declared, but CPU/GPU variant is ambiguous |
| `fastapi` | Yes | No | Missing from dependency file |
| `uvicorn` | Required to run API, mentioned by architecture but not imported directly in source | No | Missing from dependency file |
| `python-multipart` / `multipart` | Required by FastAPI file upload endpoint | No | Missing from dependency file |
| `PyMuPDF` / `pymupdf` / `fitz` | Yes (`import pymupdf`) | No | Missing from dependency file |
| `Pillow` | Yes (`from PIL import ...`) | No | Missing from dependency file |
| `fpdf2` / `fpdf` | Yes (`from fpdf import FPDF`) | No | Missing from dependency file |
| `arabic-reshaper` | Yes | No | Missing from dependency file |
| `python-bidi` | Yes (`from bidi.algorithm import get_display`) | No | Missing from dependency file |
| `pytest` | Not imported by source, but relevant for testing | No | No test dependency file present |

### Reproducibility observations

- `requirements.txt` is fully unpinned. No versions are constrained.
- The repository does not document a Python version.
- The repository does not document the intended Conda environment except in the ticket text, not in repository files.
- The repository does not document how to choose the correct CPU vs. GPU Paddle package.
- `api.py:35` depends on an external sibling repository path: `../medical_expert_system/knowledge_base/tests.json`.

## Tests And Verification Assets

### Existing automated tests

- No `tests/` directory exists.
- No `test_*.py` files exist in the repository.
- No `pytest.ini`, `tox.ini`, or `noxfile.py` exists.
- No API tests, OCR tests, PDF tests, Arabic / RTL tests, or regression tests were found.

### Existing example and generated assets

| Asset | Role |
| --- | --- |
| `example.jpg` | Single repository-shipped input sample |
| `generateTests.py` | Can generate synthetic English and Arabic lab-report images and PDFs if its undeclared dependencies are installed |
| `table_row_building_output1/` contents | Previously generated example outputs, including `table_rows_result.json`, `table_rows_result.html`, `ocr_tokens.json`, and annotated PNGs |

## Repository Hygiene Observations

- There is no root-level `.gitignore`.
- `git ls-files` shows generated artifacts under `table_row_building_output1/` are tracked by Git.
- `git status --short` shows additional deleted generated files under `uploads/` and unrelated local modifications already present before this ticket work.
- `__pycache__` directories exist and are untracked.

## Confirmed High-Level System Summary

- The current system is a table-oriented OCR pipeline optimized for lab-report style documents with a detectable header row.
- It supports both image inputs and PDF inputs at the pipeline level.
- It performs header-based column discovery before row extraction.
- It normalizes extracted rows using static medical dictionaries and lightweight validators.
- It exports JSON, HTML, and image overlays for image inputs.
- The API layer adds KBS-specific mapping on top of the OCR pipeline but introduces shared-state, privacy, and portability risks.

## Unverified Runtime Dependencies

These are not confirmed from execution, only inferred from code:

- Whether `env11` actually contains the required Python packages
- Whether PaddleOCR models are already available locally
- Whether the configured Paddle runtime can use CPU or GPU successfully
- Whether the external KBS JSON file exists at the relative path used by `api.py`
- Whether the current PaddleOCR version matches the code's dual `predict` / `ocr` fallback logic
