# MANUAL_VERIFICATION_GUIDE

## Purpose

This guide is designed for local execution inside the user's Windows Conda environment `env11`.

Important constraints:

- These commands are read-only with respect to package installation.
- They do not install, upgrade, downgrade, or remove dependencies.
- The static audit did not execute the project.
- Copy back console output, errors, and generated-file lists exactly as observed.

## Working Directory

Run all commands from the repository root:

```powershell
cd C:\Users\Mohanad\Desktop\B3basat\1
```

## A. Environment Activation

Run exactly:

```powershell
conda activate env11
conda info --envs
where.exe python
python --version
python -c "import sys; print(sys.executable)"
python -m pip --version
```

Record:

- Which `python.exe` is active
- Python version
- Pip version
- Whether `env11` is clearly the active Conda environment

## B. Installed Packages

### Pip package metadata

```powershell
python -m pip show paddlepaddle paddleocr opencv-python numpy PyMuPDF fastapi uvicorn python-multipart pytest pillow fpdf2 arabic-reshaper python-bidi
```

### Import-level presence check

```powershell
python -c "import importlib.util as u; mods=['paddle','paddleocr','cv2','numpy','fitz','pymupdf','fastapi','uvicorn','multipart','pytest','PIL','fpdf','arabic_reshaper','bidi']; print({m: bool(u.find_spec(m)) for m in mods})"
```

What to record:

- Package versions that are found
- Packages missing from `pip show`
- Modules missing from the import-level check

## C. Paddle Runtime

Run exactly:

```powershell
python -c "import paddle; print('paddle_version=', paddle.__version__)"
python -c "import paddle; print('compiled_with_cuda=', paddle.is_compiled_with_cuda())"
python -c "import paddle; print('cuda_device_count=', paddle.device.cuda.device_count() if paddle.is_compiled_with_cuda() else 0)"
python -c "import paddle; print('current_device=', paddle.device.get_device())"
```

Record:

- Paddle version
- Whether Paddle was compiled with CUDA
- CUDA device count
- Current Paddle device string

## D. Project Imports

### Safe module import sweep

This command avoids importing `api.py` directly because `api.py` initializes the OCR engine and creates runtime directories at import time.

```powershell
python -c "import importlib; mods=['main','pipeline','preprocessing','config.settings','config.column_aliases','core.models','input.file_detector','input.document_loader','input.pdf_loader','io_utils.image_io','layout.line_reconstructor','layout.header_detector','layout.row_builder','ocr.paddle_engine','postprocessing.dictionaries','postprocessing.normalizers','postprocessing.validators','postprocessing.row_postprocessor','exporters.json_exporter','exporters.html_exporter','visualization.drawer','adapters.kbs_adapter']; [importlib.import_module(m) for m in mods]; print('safe project imports OK')"
```

Record:

- Whether the import sweep succeeds
- The first traceback line if it fails
- Which module import failed first

## E. CLI Smoke Test

### Confirmed current CLI interface

The current CLI does **not** accept an input path flag. It starts interactively and prompts for:

1. input image or PDF path
2. preprocessing choice number

### Image smoke test using the repository sample

Working directory:

```powershell
cd C:\Users\Mohanad\Desktop\B3basat\1
```

Command:

```powershell
python main.py --output .\manual_cli_output --device cpu --lang ar --min-match-score 0.78 --y-tolerance 18
```

At the prompts, enter:

```text
.\example.jpg
4
```

Meaning:

- input file: `example.jpg`
- preprocessing choice: `4` -> `enhanced`

### Expected output directory

`.\manual_cli_output`

### Files expected on a successful image run

- `manual_cli_output\table_rows_result.json`
- `manual_cli_output\ocr_tokens.json`
- `manual_cli_output\table_rows_result.html`
- `manual_cli_output\annotated_columns.png`
- `manual_cli_output\annotated_rows.png`
- `manual_cli_output\annotated_columns_and_rows.png`
- `manual_cli_output\preprocessing_steps\...`

### Console messages that should appear if the run progresses normally

You should see messages similar to:

- `Creating PaddleOCR engine...`
- `Please enter the path of the image/PDF file or 0 to exit:`
- `Choose preprocessing method:`
- `Starting pipeline...`
- `Input is image.`
- `Running preprocessing before OCR...`
- `Loading document as tokens...`
- `Tokens found: <number>`
- `Detecting header columns...`
- `Building table rows...`
- `Rows found: <number>`
- `Postprocessing finished.`
- `Saved JSON result to: ...`
- `Saved tokens to: ...`
- `Saved HTML table to: ...`

### Optional PDF smoke test

The current repository does not ship a sample PDF. If you already have a local PDF report, rerun:

```powershell
python main.py --output .\manual_cli_pdf_output --device cpu --lang ar --min-match-score 0.78 --y-tolerance 18
```

Then enter:

```text
<full-or-relative-path-to-your-pdf>
4
```

Do not invent a PDF path if you do not have one.

### If the CLI test fails

Send back:

- the exact command used
- the exact prompt answers entered
- the full traceback
- the last 20 console lines before failure
- the list of files that were created before failure, if any

## F. API Smoke Test

### Confirmed current startup command

Use the repository root as the working directory:

```powershell
cd C:\Users\Mohanad\Desktop\B3basat\1
uvicorn api:app --host 127.0.0.1 --port 8000
```

### Confirmed current URLs

- Home: `http://127.0.0.1:8000/`
- Swagger UI: `http://127.0.0.1:8000/docs`
- Analyze endpoint: `http://127.0.0.1:8000/api/analyze`

### Important current API limitation

- The API currently rejects `.pdf`.
- Use an image such as `example.jpg`.

### PowerShell request example

```powershell
Invoke-RestMethod -Uri 'http://127.0.0.1:8000/api/analyze' -Method Post -Form @{
    file = Get-Item '.\example.jpg'
    sex = 'female'
    age = '30'
} | ConvertTo-Json -Depth 10
```

### `curl.exe` request example

```powershell
curl.exe -X POST "http://127.0.0.1:8000/api/analyze" -F "file=@example.jpg" -F "sex=female" -F "age=30"
```

### API startup result to record

- Whether Uvicorn starts successfully
- Whether OCR engine initialization logs appear
- Whether `/docs` opens
- Whether `/` returns the expected JSON payload

### API request result to record

- HTTP status code
- Full response body
- Whether `file_path` is present in the response
- Whether `kbs_payload` is populated
- Whether a `500` occurs because `../medical_expert_system/knowledge_base/tests.json` is missing

### If the API test fails

Send back:

- full Uvicorn startup log
- full request traceback if one appears in the server console
- the exact client command used
- the exact JSON response body

## G. Manual Result Checklist

For every CLI run or API request, record all of the following:

- input filename
- input type
- image dimensions or PDF page count
- command used
- interactive prompt answers, if any
- exit code
- total execution time
- OCR token count
- header detected or not
- number of extracted rows
- output files generated
- API status code, if applicable
- response body, if applicable
- warnings printed
- full traceback on failure

## H. Manual Visual Verification

### For image CLI runs

Inspect:

- `manual_cli_output\preprocessing_steps\00_original.png`
- `manual_cli_output\preprocessing_steps\09_contrast_enhanced.png`
- `manual_cli_output\preprocessing_steps\10_adaptive_threshold.png`
- `manual_cli_output\preprocessing_steps\11_otsu_threshold.png`
- `manual_cli_output\preprocessing_steps\12_sharpened.png`
- `manual_cli_output\annotated_columns.png`
- `manual_cli_output\annotated_rows.png`
- `manual_cli_output\annotated_columns_and_rows.png`
- `manual_cli_output\table_rows_result.json`
- `manual_cli_output\table_rows_result.html`

Check manually:

- whether the selected preprocessing output is actually more readable
- whether the detected header box matches the true table header
- whether the estimated column separators align with the table
- whether each row box corresponds to one real lab row
- whether test names are complete
- whether result values, units, and reference ranges are assigned to the right columns
- whether any patient-info or footer lines were misclassified as rows

### For scanned PDF runs

Inspect:

- `manual_cli_pdf_output\pdf_pages\page_<n>.png`
- `manual_cli_pdf_output\pdf_preprocessing_steps\page_<n>\...`
- `manual_cli_pdf_output\table_rows_result.json`
- `manual_cli_pdf_output\ocr_tokens.json`

Check manually:

- whether page renderings are sharp enough
- whether page-specific preprocessing helped or harmed OCR readability
- whether rows from different pages appear mixed together
- whether repeated headers appear as data rows

### For API runs

Inspect:

- whether `uploads\` gained a retained copy of the uploaded file
- whether `table_row_building_output1\` changed after the request
- whether a previous request's output was overwritten

## What To Send Back After Manual Verification

Send back:

1. the filled `MANUAL_VERIFICATION_RESULT_TEMPLATE.md` content
2. CLI console output
3. API console output
4. the first 100 lines of any traceback
5. a directory listing of generated output files
6. screenshots of the most important incorrect outputs, if available
