# API-003 Manual Runtime Guide

## Start The API

```powershell
C:\Users\Mohanad\.conda\envs\env311\python.exe -m uvicorn api.app:app --host 127.0.0.1 --port 8000
```

URLs:

- `http://127.0.0.1:8000/docs`
- `http://127.0.0.1:8000/redoc`
- `http://127.0.0.1:8000/health`
- `http://127.0.0.1:8000/api/v1/health/ready`

## Runtime Checks

Local import/OpenAPI check without starting a server:

```powershell
C:\Users\Mohanad\.conda\envs\env311\python.exe scripts\check_api_runtime.py
```

Generate local runtime PDF inputs before smoke or Swagger file-upload checks:

```powershell
C:\Users\Mohanad\.conda\envs\env311\python.exe runtime_pdf_test_pack\generate_pdf_test_pack.py
```

Smoke check against a running API:

```powershell
C:\Users\Mohanad\.conda\envs\env311\python.exe scripts\run_api_smoke.py --file runtime_pdf_test_pack\generated_inputs\native_english_single.pdf --profile report
```

Runtime pack:

```powershell
C:\Users\Mohanad\.conda\envs\env311\python.exe runtime_api_test_pack\run_api_runtime_pack.py
```

The runtime pack regenerates or reuses local `runtime_pdf_test_pack/generated_inputs/` and writes ignored summaries under `runtime_api_test_pack/generated_results/`.

## Swagger Manual Steps

1. Open `http://127.0.0.1:8000/docs`.
2. Expand `POST /api/v1/ocr/analyze`.
3. Click `Try it out`.
4. Upload `runtime_pdf_test_pack/generated_inputs/native_english_single.pdf`.
5. Do not set a `language` field.
6. Execute and inspect `X-Request-ID`, `response_profile`, and `report`.
7. Repeat with `response_profile=full` only when detailed debug evidence is needed.
8. Upload `runtime_pdf_test_pack/generated_inputs/scanned_arabic_single.pdf`.
9. Execute without a `language` field.

## OpenAPI Artifact

Regenerate:

```powershell
C:\Users\Mohanad\.conda\envs\env311\python.exe scripts\export_openapi.py
```

Check deterministically:

```powershell
C:\Users\Mohanad\.conda\envs\env311\python.exe scripts\export_openapi.py --check
```
