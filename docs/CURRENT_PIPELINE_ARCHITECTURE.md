# CURRENT_PIPELINE_ARCHITECTURE

## Scope

This document describes the current implementation only. It does not propose fixes.

## CLI Workflow Trace

### Entry sequence

1. `main.py:20-33` parses CLI flags.
2. `main.py:75-86` builds an `AppSettings` instance with an empty `image_path`.
3. `main.py:88-89` creates a PaddleOCR engine once by calling `create_paddle_engine(settings)`.
4. `main.py:91-116` enters an interactive loop:
   - asks for input path
   - optionally exits when the user enters `0`
   - asks which preprocessing step to use
   - mutates the existing `settings` object
   - calls `run_pipeline(settings, ocr=ocr)`

### Current CLI behavior notes

- The CLI does not accept an input path flag. Input is collected interactively through `input()`.
- The OCR engine is initialized once before the loop, not once per document.
- Preprocessing selection is manual and single-choice. The code does not rank multiple preprocessing candidates.

### CLI step-by-step trace

| Step | File / function | Inputs | Outputs | Side effects | Failure behavior |
| --- | --- | --- | --- | --- | --- |
| Parse flags | `main.py:20-33` `parse_args()` | CLI args | `argparse.Namespace` | None | `argparse` exits on invalid flags |
| Build settings | `main.py:75-86` | Parsed args | `AppSettings` | None | None in current code |
| Create OCR engine | `main.py:88-89` -> `ocr/paddle_engine.py:7-23` | `device`, `paddle_lang` | PaddleOCR instance | May import PaddleOCR and trigger model loading / cache usage | Import or initialization exceptions propagate |
| Ask for input path | `main.py:36-44` | Interactive stdin | `str` | Console I/O | Loops until non-empty input |
| Ask for preprocessing mode | `main.py:46-69` | Interactive stdin | `(use_preprocessing, step_name)` | Console I/O | Loops until a valid choice is entered |
| Run pipeline | `pipeline.py:26-170` | `AppSettings`, OCR engine | `dict[str, Any]` | Writes output files, prints logs | Raises on unsupported file type, read errors, OCR failure, or zero tokens |

### Mermaid diagram: current CLI flow

```mermaid
flowchart TD
    A[python main.py ...] --> B[parse_args]
    B --> C[Build AppSettings]
    C --> D[create_paddle_engine once]
    D --> E{Interactive loop}
    E --> F[ask_image_path]
    F -->|0| Z[Exit]
    F --> G[ask_preprocessing_step]
    G --> H[run_pipeline(settings, shared_ocr)]
    H --> I[detect_file_type]
    I -->|image| J[Optional preprocess_document]
    I -->|pdf| K[Skip top-level image preprocessing]
    J --> L[load_document_as_tokens]
    K --> L
    L -->|image| M[run_paddle_ocr]
    L -->|pdf| N[load_pdf_pages_as_tokens]
    N --> O{Per page}
    O -->|digital| P[extract_tokens_from_pdf_page]
    O -->|scanned| Q[render page -> optional preprocess -> OCR]
    M --> R[detect_header_columns]
    P --> R
    Q --> R
    R --> S[build_table_rows]
    S --> T[postprocess_rows]
    T --> U[Write JSON, tokens JSON, HTML]
    U --> V{Image input?}
    V -->|yes| W[Draw annotated PNGs]
    V -->|no| X[Skip image annotations]
    W --> E
    X --> E
```

## Central Pipeline Trace

### `pipeline.py:26-170` `run_pipeline(settings, ocr=None)`

| Phase | Current implementation |
| --- | --- |
| Output directory setup | `output_dir.mkdir(parents=True, exist_ok=True)` creates or reuses the selected output directory |
| File-type detection | `detect_file_type(settings.image_path)` from `input/file_detector.py:8-18` |
| Image branch | Optional preprocessing via `preprocess_document`, then `read_image` for later annotations |
| PDF branch | Skips top-level preprocessing and annotation loading; PDF work happens inside `load_document_as_tokens` |
| OCR / token loading | `load_document_as_tokens(file_path=ocr_input_path, settings=settings, ocr=ocr)` |
| Empty-result check | Raises `RuntimeError("No tokens extracted from input file.")` |
| Header detection | `detect_header_columns(tokens, y_tolerance=settings.y_tolerance, min_score=settings.min_match_score)` |
| Row building | `build_table_rows(detection_result)` |
| Postprocessing | `postprocess_rows(rows)` returns normalized rows plus metadata |
| JSON export | Writes `table_rows_result.json` |
| Token export | Writes `ocr_tokens.json` |
| HTML export | Calls `full_result_to_html_table(...)` and writes `table_rows_result.html` |
| Debug images | For image inputs only: `annotated_columns.png`, `annotated_rows.png`, `annotated_columns_and_rows.png` |
| Console preview | Prints every extracted row and every cell key/value pair |

### Full result schema as currently built

`pipeline.py:101-110` creates:

- `input_path`
- `ocr_input_path`
- `input_type`
- `preprocessing_used`
- `preprocessing_step`
- `header_detection`
- `rows`
- `postprocessing`

## Input Detection, Loading, And OCR

### File type detection

- `input/file_detector.py:4-5` declares image and PDF extensions.
- `input/file_detector.py:8-18` returns `"image"` or `"pdf"`, otherwise raises `ValueError`.

### Image loading path

- `input/document_loader.py:27-28` directly calls `run_paddle_ocr(file_path, settings, ocr=ocr)` for images.
- `io_utils/image_io.py:7-14` reads images through `np.fromfile` + `cv2.imdecode`.
- `pipeline.py:61-62` loads the OCR input image again for annotation output.

### PDF loading path

- `input/document_loader.py:30-35` delegates PDFs to `load_pdf_pages_as_tokens`.
- `input/pdf_loader.py:124-189` iterates pages and handles each page independently only for token extraction, not for later header detection and row building.

## Preprocessing Pipeline Analysis

### Current selection strategy

- Preprocessing is manual in the CLI and controlled by `settings.use_preprocessing` plus `settings.preprocessing_step`.
- The API always uses preprocessing defaults from `AppSettings`, because `extract()` does not override `use_preprocessing` or `preprocessing_step`.
- The pipeline does not score candidate images or automatically choose the best OCR result.

### Step-by-step preprocessing table

| Operation | File / function | Technique | Parameters | Fixed or adaptive | What it may help | What it may damage | Automatic evaluation? |
| --- | --- | --- | --- | --- | --- | --- | --- |
| Save original | `preprocessing.py:177` | Raw image snapshot | none | Fixed | Traceability | none | No |
| Grayscale conversion | `preprocessing.py:80`, `189` | `cv2.cvtColor(..., COLOR_BGR2GRAY)` | none | Fixed | Removes color noise | Can remove colored cues | No |
| Gaussian blur | `preprocessing.py:83-84` | `cv2.GaussianBlur` | kernel `(5, 5)`, sigma `0` | Fixed | Smooths noise before edge detection | Can soften thin text | No |
| Edge detection | `preprocessing.py:86-87` | `cv2.Canny` | thresholds `75`, `200` | Fixed | Finds document borders | Can fail on low-contrast or very noisy images | No |
| Contour closing | `preprocessing.py:90-92` | morphological close | kernel `(5, 5)`, `iterations=2` | Fixed | Closes broken page borders | Can merge nearby noise | No |
| Contour filtering | `preprocessing.py:104-120` | area + polygon approximation | minimum area `5%`, maximum area `98%`, epsilon `0.02 * perimeter` | Fixed | Rejects tiny noise and full-frame border | Can miss small receipts or tightly cropped pages | No |
| Perspective correction | `preprocessing.py:37-65`, `181-187` | 4-point transform | based on detected contour | Adaptive contour selection, fixed transform math | Corrects tilted page photos | Can warp incorrectly if wrong contour chosen | No |
| Shadow removal | `preprocessing.py:138-146`, `192-193` | morphology close + divide normalization | kernel `(25, 25)`, scale `255` | Fixed | Flattens uneven lighting | Can wash out faint text or colored marks | No |
| Contrast enhancement | `preprocessing.py:195-200` | CLAHE | `clipLimit=2.0`, `tileGridSize=(8, 8)` | Fixed | Improves faint grayscale text | Can amplify noise | No |
| Adaptive threshold | `preprocessing.py:202-210` | `cv2.adaptiveThreshold` | Gaussian, block size `31`, constant `15` | Adaptive per neighborhood, fixed constants | Useful on uneven backgrounds | Can break smooth grayscale glyphs and thin punctuation | No |
| Otsu threshold | `preprocessing.py:212-218` | `cv2.threshold(... + OTSU)` | Otsu global threshold | Adaptive global threshold, fixed algorithm | Useful when foreground/background are separable | Can fail on shadows or gradients | No |
| Sharpening | `preprocessing.py:220-228` | `cv2.filter2D` | kernel `[[0,-1,0],[-1,5,-1],[0,-1,0]]` | Fixed | Sharpens blurred characters | Can amplify OCR artifacts and noise halos | No |
| Resizing | Not present | N/A | N/A | N/A | N/A | N/A | N/A |
| Deskewing | Not present as a text-line skew stage | N/A | N/A | N/A | N/A | N/A | N/A |

### Current preprocessing outputs

For image inputs:

- `preprocessing_steps/00_original.png`
- `preprocessing_steps/01_resized.png`
- `preprocessing_steps/02_gray.png`
- `preprocessing_steps/03_blurred.png`
- `preprocessing_steps/04_edges.png`
- `preprocessing_steps/04_1_edges_closed.png`
- `preprocessing_steps/05_detected_document.png`
- `preprocessing_steps/06_cropped.png`
- `preprocessing_steps/06_warped.png` or `06_warped_fallback_original.png`
- `preprocessing_steps/07_warped_gray.png`
- `preprocessing_steps/08_shadow_removed.png`
- `preprocessing_steps/09_contrast_enhanced.png`
- `preprocessing_steps/10_adaptive_threshold.png`
- `preprocessing_steps/11_otsu_threshold.png`
- `preprocessing_steps/12_sharpened.png`

For scanned PDF pages:

- `pdf_pages/page_<n>.png`
- `pdf_preprocessing_steps/page_<n>/...same step files...`

## OCR Engine Integration

### Initialization

- `ocr/paddle_engine.py:7-23` imports `PaddleOCR` inside `create_paddle_engine`.
- Newer API attempt:
  - `lang=settings.paddle_lang`
  - `device=settings.device`
  - `use_doc_orientation_classify=False`
  - `use_doc_unwarping=False`
  - `use_textline_orientation=False`
- Legacy fallback on `TypeError`:
  - `lang=settings.paddle_lang`
  - `use_angle_cls=False`
  - `use_gpu=settings.device.lower().startswith("gpu")`

### Initialization lifetime

- CLI: initialized once before the interactive loop (`main.py:88-89`).
- API: initialized once at import time in a module-level global (`api.py:62-63`).

### Model-loading behavior

- No local model directory is specified.
- No model download guard exists in the repository.
- Actual cache location and download behavior are unverified because the project was not executed.

### Runtime invocation path

- `ocr/paddle_engine.py:114-132` first tries `ocr.predict(image_path)`.
- If any exception occurs there, it is silently ignored.
- If no tokens are returned, or if the first call fails, the code tries `ocr.ocr(image_path, cls=False)`.
- If the legacy call fails, it raises `RuntimeError("PaddleOCR failed: ...")`.

### Output parsing

| Output style | Function | Current parsing logic |
| --- | --- | --- |
| Modern `predict()` style | `ocr/paddle_engine.py:26-64` | Reads `res.json["res"]` or dict-like `res`, then `overall_ocr_res`, then `rec_texts`, `rec_scores`, `rec_boxes` |
| Legacy `ocr()` style | `ocr/paddle_engine.py:67-111` | Expects polygon + recognition tuple, computes axis-aligned min/max bounding box |

### Confidence extraction

- Modern path: `rec_scores[i]` if present, else `None`.
- Legacy path: `float(rec[1])` if tuple length is at least 2, else `None`.
- Digital PDF path: confidence is hardcoded to `1.0` in `input/pdf_loader.py:43-50`.

### Bounding-box normalization

- OCR image tokens use axis-aligned `[x1, y1, x2, y2]`.
- Legacy polygon OCR results are collapsed to axis-aligned bounding boxes.
- Digital PDF words are converted directly to integer boxes from PDF word coordinates.

### Hidden or ignored exceptions

- `ocr/paddle_engine.py:117-126` suppresses every exception from `predict()` without logging it.
- This means version mismatch and real OCR failures can be hidden until the legacy path also fails.

## Layout And Table Reconstruction

### OCR token model

- `core/models.py:5-12` `OCRToken` fields:
  - `text`
  - `bbox`
  - `confidence`
  - `cx`
  - `cy`

### OCR line model

- `core/models.py:14-22` `OCRLine` fields:
  - `line_id`
  - `text`
  - `tokens`
  - `bbox`
  - `avg_confidence`
  - `cy`

### Raw row model

- `core/models.py:35-43` `RawTableRow` fields:
  - `row_id`
  - `line_id`
  - `raw_text`
  - `bbox`
  - `avg_confidence`
  - `cells`
  - `cell_tokens`

### Token center calculation

- `utils/geometry.py:4-6` computes centers as the midpoint of `[x1, y1, x2, y2]`.

### Line clustering

- `layout/line_reconstructor.py:5-40` sorts tokens by `cy`.
- A token joins the first existing group whose average `cy` differs by at most `y_tolerance`.
- There is no clustering by page, by local region, or by column.

### Token ordering

- After line grouping, each line's tokens are sorted by ascending `cx`.
- This is a strict left-to-right ordering rule regardless of language.

### Arabic RTL and mixed Arabic-English behavior

- Confirmed code behavior: there is no RTL-aware token ordering in `layout/line_reconstructor.py`.
- Confirmed code behavior: text normalization in `utils/text.py` does not reorder tokens.
- Unverified runtime implication: Arabic multi-token headers and cells may appear in reversed word order if PaddleOCR returns separate word boxes.

### Header alias matching

- Column aliases live in `config/column_aliases.py:1-78`.
- `layout/header_detector.py:30-40` generates 1-gram, 2-gram, and 3-gram candidate phrases from each reconstructed line.
- `layout/header_detector.py:11-27` compares each phrase to every alias using fuzzy similarity from `utils/text.py:31-44`.

### Fuzzy scoring

- Exact match returns `1.0`.
- Substring containment returns `0.92`.
- Otherwise `SequenceMatcher(...).ratio()` is used.

### Header scoring

- `layout/header_detector.py:96-113` scores candidate header lines using:
  - `len(found_columns) * 2`
  - `+2` if `test_name` is present
  - `+2` if `result_value` is present
  - `+1` if `reference_range` is present
  - `+1` if `unit` is present
  - `+ average match score`

### Column-boundary inference

- `layout/header_detector.py:116-137` sorts matched columns by `x_center`.
- The estimated left/right boundaries are midpoints between adjacent column centers.
- The first column gets `x_min_estimated = 0`.
- The last column gets `x_max_estimated = None`.

### Row assignment

- `layout/row_builder.py:59-94` assigns every token in a line to a column by x-position only.
- If a token falls outside all estimated ranges, `layout/row_builder.py:25-34` assigns it to the nearest column center.
- The imported semantic classifier helpers are not used during assignment.

### Row filtering

- `layout/row_builder.py:97-113` only accepts a row if:
  - `test_name` exists, and
  - at least one of `result_value`, `reference_range`, `unit`, or `flag` exists

### Footer and patient-information exclusion

- `layout/row_builder.py:37-56` uses a small hardcoded English-only phrase list:
  - `end of report`
  - `test report`
  - `patient`
  - `referred dr`
  - `reported dt`
  - `collection dt`
  - `***`

### Multi-line test names and reference ranges

- There is no line-merging stage after line reconstruction.
- Every accepted row comes from exactly one `OCRLine`.
- Continuation lines without their own `test_name` are discarded.

### Repeated headers and multiple tables

- Only one best header line is selected for the entire document.
- `layout/row_builder.py:129-140` skips only that one `header_line_id`.
- Later repeated headers can be treated as normal data rows.

### Missing-header behavior

- `layout/row_builder.py:116-118` returns an empty row list if header detection failed.

### Non-tabular report behavior

- The architecture assumes a table with recognizable headers.
- There is no fallback extraction strategy for narrative or free-form report layouts.

## PDF Handling Analysis

### Digital PDF handling

- `input/pdf_loader.py:56-68` treats a page as digital if `len(page.get_text("words")) >= 10`.
- `input/pdf_loader.py:12-53` extracts each word directly and assigns `confidence=1.0`.
- Coordinates are kept in PDF page units.

### Scanned PDF handling

- `input/pdf_loader.py:71-95` renders the page to PNG at `dpi=300`.
- `input/pdf_loader.py:156-175` optionally preprocesses the rendered page and runs PaddleOCR on it.
- OCR coordinates are in rendered-image pixel units.

### Distinguishing digital vs scanned pages

- The distinction is based only on a fixed word-count threshold (`min_words=10`).
- No image analysis, OCR confidence, or PDF object inspection is used beyond `get_text("words")`.

### Coordinate offsets

- `input/pdf_loader.py:121-123` starts `y_offset = 0` and `page_gap = 1000`.
- `input/pdf_loader.py:188` increments `y_offset` by `page_height + page_gap`.
- `page_height` comes from `page.rect.height`, which is in PDF page units.
- `offset_tokens_y()` only adds this y-offset; it does not scale scanned-page OCR coordinates back to PDF units.

### Multi-page handling

- All tokens from all pages are concatenated into one list.
- Header detection and row building run once on the combined token list.
- There is no per-page header detection stage.

### Page-layout independence

- Each page is handled independently only during OCR / token extraction.
- Later stages assume a single global header and single global column layout.
- Mixed page layouts are therefore not isolated safely.

### Mixed digital and scanned PDFs

- Confirmed code path: mixed mode is attempted because each page is classified independently.
- Confirmed architectural risk: digital pages use PDF units while scanned pages use rendered-image pixels, but both are merged into one token stream.

### Resource and memory risks

- Rendering at `300 DPI` creates large page images.
- No page-count limit exists.
- No file-size limit exists.
- No streaming or chunked persistence logic exists for long PDFs.

## Postprocessing And Medical Normalization

### Safe formatting normalization versus heuristic correction

| Category | Current functions | Notes |
| --- | --- | --- |
| Safe-ish formatting normalization | `normalize_spaces`, Arabic-digit conversion inside `normalize_number_text`, hyphen cleanup in `normalize_reference_range` | Mostly string cleanup |
| Heuristic correction | `normalize_number_text` (`O -> 0`, `o -> 0`, comma to decimal point), fuzzy test-name normalization, fuzzy unit normalization, result flag extraction from joined values | Can alter meaning |
| Medical semantic inference | `normalize_lab_test_name` using large alias dictionaries, API-side KBS mapping in `adapters/kbs_adapter.py` | Maps OCR text to canonical medical concepts |

### Numeric cleanup

- `postprocessing/normalizers.py:34-62`:
  - strips whitespace
  - converts Arabic digits to ASCII digits
  - converts Arabic decimal separator and comma to `.`
  - converts both `O` and `o` to `0`
  - removes all internal whitespace

### Result value normalization

- `postprocessing/normalizers.py:155-209`
- Recognized qualitative values:
  - `Negative`
  - `Positive`
  - `Reactive`
  - `Non-reactive`
  - `Present`
  - `Absent`
  - `Trace`
  - `Normal`
- Recognized numeric pattern:
  - `[<>]?\d+(\.\d+)?`
- Recognized compact numeric+flag form:
  - `12.5H`
  - `7.2L`

### Reference-range normalization

- `postprocessing/normalizers.py:212-246`
- Cleans dash variants and `to` / `TO`.
- Returns either a normalized qualitative label or a cleaned string.
- Does not parse structured low/high numeric bounds.

### Flag normalization

- `postprocessing/normalizers.py:249-277`
- Maps aliases such as `high`, `hi`, `low`, `lo`, `n` to canonical values.

### Unit normalization

- `postprocessing/normalizers.py:113-152` fuzzily maps against `UNIT_DICTIONARY`.
- Minimum unit match score is `0.75`.

### Test-name normalization

- `postprocessing/normalizers.py:65-110` fuzzily maps against `LAB_TEST_DICTIONARY`.
- Minimum score is `0.78`.
- Raw source dictionaries live in `postprocessing/dictionaries.py:8-1032`.

### Validation logic

- `postprocessing/row_postprocessor.py:67-83` validates each normalized field.
- Result validation: real numeric or allowed qualitative values
- Unit validation: unit may be missing, otherwise must be in `UNIT_DICTIONARY`
- Reference-range validation: current implementation always returns `True`
- Flag validation: must be `H`, `L`, or `Normal`

### Raw OCR preservation

- `rows_to_json` preserves `raw_text`, `bbox`, `avg_confidence`, and `cell_tokens`.
- `postprocess_row` stores `original_cells` in metadata.
- Normalized values replace `row.cells` in the returned rows.

### Normalization confidence storage

- There is no single row-level normalization confidence score.
- Per-field metadata stores:
  - fuzzy match score for test names
  - fuzzy match score for units
  - result-value type information
  - flag-extraction information

### Cross-field medical consistency

- No cross-field clinical consistency checks were found.
- The code does not compare `result_value` against parsed `reference_range`.
- The code does not validate unit compatibility against the normalized test name.

## API Workflow Trace

### Application initialization

- `api.py:15-19` creates `FastAPI(...)`.
- `api.py:22-26` creates `uploads/` and `table_row_building_output1/` immediately at import time.
- `api.py:50-64` creates `BASE_SETTINGS` and `OCR_ENGINE` once at import time.

### Endpoints

| Endpoint | Method | Function | Purpose |
| --- | --- | --- | --- |
| `/` | `GET` | `home()` | Basic status payload with docs and analyze endpoint paths |
| `/api/analyze` | `POST` | `analyze_file(...)` | Upload an image, run OCR pipeline, map rows into KBS payload |

### Accepted request format

- `multipart/form-data`
- fields:
  - `file` required
  - `sex` optional form field, default `"female"`
  - `age` optional form field, `float | None`

### Allowed extensions

- `api.py:38-47` allows:
  - `.jpg`
  - `.jpeg`
  - `.png`
  - `.webp`
  - `.bmp`
  - `.tif`
  - `.tiff`
- `.pdf` is explicitly commented out.

### Uploaded-file storage

- `api.py:196-201` writes the upload to `uploads/<uuid4>.<ext>`.
- No content sniffing or signature validation exists.

### Pipeline invocation

- `api.py:125-142` `extract(image_path)` builds a new `AppSettings` object per request.
- `api.py:140` calls `run_pipeline(settings, ocr=OCR_ENGINE)`.
- The shared `OCR_ENGINE` is reused.

### Response construction

- `api.py:205-216` trims each row to:
  - `row_id`
  - `cells`
  - `ocr_confidence`
- `api.py:218-225` loads external KBS test metadata.
- `api.py:220-225` calls `rows_to_kbs_payload(...)`.
- `api.py:233-257` returns a JSON object containing:
  - `success`
  - `filename`
  - `saved_as`
  - `file_path`
  - `ocr`
  - `kbs_ready`
  - `kbs_payload`
  - `mapping`

### Error handling

- Missing filename -> `400`
- Unsupported extension -> `400`
- Invalid `sex` -> `400`
- Missing external KBS file -> `500`
- Any other exception -> `500` with `Processing failed: ...`

### Temporary-file cleanup

- `api.py:271-272` closes the upload file handle.
- The saved file on disk is not deleted.
- Generated outputs in `table_row_building_output1/` are not deleted.

### Concurrency behavior

Confirmed facts:

- Blocking OCR and file I/O run directly inside an `async def` endpoint.
- The endpoint writes all pipeline outputs to one shared directory with fixed filenames.
- A shared global OCR engine is reused without explicit synchronization.

Unverified runtime implication:

- Thread safety of the shared OCR engine depends on PaddleOCR internals and was not validated.

### API-specific inconsistencies and exposures

- The API does not accept PDF even though the pipeline does.
- The API response exposes the saved internal upload path.
- The API does not define Pydantic request or response schemas.
- The API drops `avg_confidence` from pipeline rows and replaces it with an always-empty `ocr_confidence` field in current code.

### Mermaid diagram: current API flow

```mermaid
flowchart TD
    A[Uvicorn imports api:app] --> B[Create uploads and output directories]
    B --> C[Create shared OCR_ENGINE]
    C --> D[POST /api/analyze]
    D --> E{filename present?}
    E -->|no| E1[HTTP 400 No file uploaded]
    E -->|yes| F{extension allowed?}
    F -->|no| F1[HTTP 400 Unsupported file type]
    F -->|yes| G{sex is male/female?}
    G -->|no| G1[HTTP 400 invalid sex]
    G -->|yes| H[Save upload to uploads/uuid.ext]
    H --> I[extract(saved_path)]
    I --> J[run_pipeline with shared OCR engine]
    J --> K[Load external KBS tests.json]
    K --> L[rows_to_kbs_payload]
    L --> M[Build JSONResponse]
    M --> N[Close UploadFile handle]
    K -->|missing file| O[HTTP 500 FileNotFoundError]
    J -->|other failure| P[HTTP 500 Processing failed]
```

## Fixed Thresholds And Hardcoded Numeric Parameters

| Value | File / function | What it controls | Why it may fail on different documents |
| --- | --- | --- | --- |
| `0.78` | `main.py:28`, `api.py:55`, `layout/header_detector.py:11`, `postprocessing/normalizers.py:67` | Header alias and lab-test fuzzy matching threshold | OCR noise and different report wording may need a different threshold |
| `18` | `main.py:29`, `api.py:56`, `layout/line_reconstructor.py:5` | Y-axis tolerance for line grouping | Fixed pixel tolerance is sensitive to image resolution and DPI |
| `3` | `layout/header_detector.py:30`, `65-69`, `149-153` | Maximum n-gram length for header matching | Longer headers cannot be matched as a single phrase |
| `2,2,1,1` | `layout/header_detector.py:101-110` | Header line scoring bonuses | Bakes in a preferred column set and weighting scheme |
| `75, 200` | `preprocessing.py:86` | Canny edge thresholds | May miss faint page borders or over-detect noisy backgrounds |
| `(5, 5)` | `preprocessing.py:83`, `90` | Gaussian blur kernel and morphology kernel | Fixed kernel sizes are scale-sensitive |
| `iterations=2` | `preprocessing.py:91` | Border closing strength | Can under-close or over-merge depending on image scale |
| `5%` | `preprocessing.py:108` | Minimum contour area as document candidate | Small documents or tight crops may be discarded |
| `98%` | `preprocessing.py:112` | Maximum contour area to reject full-frame border | Near full-frame documents may be incorrectly rejected |
| `0.02 * perimeter` | `preprocessing.py:116` | Polygon simplification epsilon | Can oversimplify or miss corner fidelity |
| `(25, 25)` | `preprocessing.py:142` | Shadow-removal morphology kernel | Strong scale sensitivity across different DPIs |
| `clipLimit=2.0`, `tileGridSize=(8,8)` | `preprocessing.py:195-198` | CLAHE contrast enhancement | Different paper textures and scanner noise may need different settings |
| `31`, `15` | `preprocessing.py:202-209` | Adaptive threshold block size and constant | Can destroy faint text or retain too much background |
| `300 DPI` | `input/pdf_loader.py:75`, `103`, `151` | PDF render resolution for scanned pages | Heavy memory use; coordinate mismatch with digital-page units |
| `10 words` | `input/pdf_loader.py:58`, `102-103`, `133` | Digital vs scanned PDF classification | Sparse digital pages can be misclassified as scanned |
| `1000` | `input/pdf_loader.py:122` | Synthetic gap between PDF pages | Not enough when scanned pages use 300-DPI pixel coordinates |
| `0.75` | `postprocessing/normalizers.py:115` | Unit fuzzy-match threshold | Unit OCR noise and format variants may need different tolerance |
| `0.82` | `adapters/kbs_adapter.py:65`, `86` | KBS test-name mapping threshold | Can reject legitimate aliases or accept wrong mappings |

## Standalone Synthetic Input Generator

`generateTests.py` is not part of the production OCR path, but it is relevant for understanding the repository:

- `generateTests.py:15-35` defines synthetic English and Arabic test rows.
- `generateTests.py:41-58` searches for a usable font.
- `generateTests.py:75-180` contains Arabic text shaping helpers for Pillow and PDF output.
- `generateTests.py:202-274` creates a clean report image.
- `generateTests.py:294-353` creates a native-text PDF.
- `generateTests.py:360-394` applies perspective, shadow, blur, and Gaussian noise distortions.
- `generateTests.py:407-448` writes four artifacts per language:
  - clean image
  - distorted image
  - native text PDF
  - image-based PDF

This script is useful as a synthetic-data utility, but its required dependencies are not declared in `requirements.txt`.
