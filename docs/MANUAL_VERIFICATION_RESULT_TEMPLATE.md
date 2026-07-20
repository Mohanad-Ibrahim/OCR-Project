# MANUAL_VERIFICATION_RESULT_TEMPLATE

Copy, fill, and send back this template after running the manual commands.

```text
OCR-001 Manual Verification Result
Date:
Operator:
Machine:

1. Environment Verification
- Conda environment activated:
- Output of `where.exe python`:
- Output of `python --version`:
- Output of `python -c "import sys; print(sys.executable)"`:
- Output of `python -m pip --version`:

2. Package Versions
- paddlepaddle:
- paddleocr:
- opencv-python:
- numpy:
- PyMuPDF:
- fastapi:
- uvicorn:
- python-multipart:
- pytest:
- pillow:
- fpdf2:
- arabic-reshaper:
- python-bidi:

3. Import-Level Module Presence
- paddle:
- paddleocr:
- cv2:
- numpy:
- fitz:
- pymupdf:
- fastapi:
- uvicorn:
- multipart:
- pytest:
- PIL:
- fpdf:
- arabic_reshaper:
- bidi:

4. GPU Status
- Paddle version:
- Compiled with CUDA:
- CUDA device count:
- Current Paddle device:

5. Safe Project Imports
- Result:
- First failing module, if any:
- Traceback, if any:

6. CLI Smoke Test
- Working directory:
- Command used:
- Prompt answer 1 (input path):
- Prompt answer 2 (preprocessing choice):
- Input filename:
- Input type:
- Image dimensions or PDF page count:
- Exit code:
- Total execution time:
- OCR token count:
- Header detected:
- Extracted row count:
- Output directory:
- Generated files:
- Console warnings:
- Full traceback on failure:

7. CLI Visual Verification
- Preprocessing output looked correct:
- Header overlay looked correct:
- Column boundaries looked correct:
- Row boxes looked correct:
- JSON looked correct:
- HTML looked correct:
- Incorrect or missing fields:
- Screenshots available:

8. API Startup
- Command used:
- Uvicorn started successfully:
- Swagger URL reachable:
- Home endpoint response:
- Startup log:
- Startup traceback, if any:

9. API Request
- Command used:
- Input filename:
- HTTP status code:
- Full response body:
- `file_path` present in response:
- `kbs_payload` populated:
- Server console warnings:
- Full traceback on failure:

10. Generated Files After API Request
- Files created under `uploads\`:
- Files changed under `table_row_building_output1\`:
- Was previous output overwritten:

11. Sample JSON Result
- Paste the smallest representative JSON fragment here:

12. Notes About Incorrect OCR Output
- Wrong test names:
- Wrong result values:
- Wrong units:
- Wrong reference ranges:
- Wrong flags:
- Repeated headers treated as rows:
- Multi-line rows broken:
- PDF pages mixed together:

13. Additional Notes
- Anything else observed:
```
