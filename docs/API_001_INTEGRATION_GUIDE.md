# API-001 Integration Guide

## Run The API

Use the existing OCR environment:

```powershell
C:\Users\Mohanad\.conda\envs\env311\python.exe -m uvicorn api.app:app --host 0.0.0.0 --port 8000
```

Swagger:

```text
http://127.0.0.1:8000/docs
```

ReDoc:

```text
http://127.0.0.1:8000/redoc
```

OpenAPI JSON:

```text
http://127.0.0.1:8000/openapi.json
```

## Health Endpoints

```powershell
curl http://127.0.0.1:8000/health
curl http://127.0.0.1:8000/api/v1/health/ready
curl http://127.0.0.1:8000/api/v1/info
```

## Analyze Endpoint

```text
POST /api/v1/ocr/analyze
```

Multipart fields:

- `file`: required PDF, PNG, JPG, or JPEG.
- `preprocessing_step`: default `enhanced`.
- `continue_on_page_error`: default `true`.
- `include_diagnostics`: default `false`.
- `response_profile`: default `report`; allowed values are `report`, `full`, `compact`, and `integration`.

API-004 removed the public `language` field. Arabic, English, and mixed Arabic/English inputs are handled automatically.

## curl Example

```bash
curl -X POST "http://127.0.0.1:8000/api/v1/ocr/analyze" \
  -H "X-Request-ID: ocr-demo-001" \
  -F "file=@report.pdf"
```

## PowerShell Example

```powershell
$form = @{
  file = Get-Item .\report.pdf
  preprocessing_step = "enhanced"
}
Invoke-RestMethod -Uri "http://127.0.0.1:8000/api/v1/ocr/analyze" -Method Post -Form $form -Headers @{"X-Request-ID"="ocr-demo-001"}
```

## Arabic Request

```powershell
$form = @{
  file = Get-Item .\arabic_report.pdf
}
Invoke-RestMethod -Uri "http://127.0.0.1:8000/api/v1/ocr/analyze" -Method Post -Form $form
```

## Python requests Example

```python
import requests

with open("report.pdf", "rb") as handle:
    response = requests.post(
        "http://127.0.0.1:8000/api/v1/ocr/analyze",
        files={"file": ("report.pdf", handle, "application/pdf")},
        headers={"X-Request-ID": "ocr-demo-001"},
        timeout=120,
    )
print(response.json())
```

## Response Profiles

The default `report` profile returns the API-004 ordered minimal report. Use `full` explicitly for the detailed debug response.

```bash
curl -X POST "http://127.0.0.1:8000/api/v1/ocr/analyze" \
  -F "file=@report.pdf" \
  -F "response_profile=report"
```

Available profiles:

```powershell
curl http://127.0.0.1:8000/api/v1/response-profiles
curl http://127.0.0.1:8000/api/v1/response-profiles/integration
```

Profile changes affect only the public response projection, not OCR processing. See `docs/API_002_RESPONSE_PROFILES_GUIDE.md`.

## JavaScript fetch Example

```javascript
const form = new FormData();
form.append("file", fileInput.files[0]);

const response = await fetch("http://127.0.0.1:8000/api/v1/ocr/analyze", {
  method: "POST",
  headers: {"X-Request-ID": "ocr-demo-001"},
  body: form
});
const data = await response.json();
```

## Response Walkthrough

All responses use one envelope:

```json
{
  "success": true,
  "request_id": "ocr-demo-001",
  "api_version": "1.0.0",
  "response_contract_version": "2.0",
  "report": {
    "status": "success",
    "document_type": "pdf",
    "pages_count": 1,
    "tests_count": 0,
    "needs_review": false,
    "review_count": 0,
    "tests": [],
    "original_filename": "report.pdf"
  },
  "error": null
}
```

Inspect `report.needs_review` and each test's `review_reasons`. A successful OCR request does not guarantee every field is accepted.

## Error Handling

Errors use the same envelope with `success: false`. Use `error.code` for programmatic handling and retain `request_id` for support reports.

## Medical Disclaimer

This API extracts structured laboratory data and does not provide medical diagnosis or treatment advice.
