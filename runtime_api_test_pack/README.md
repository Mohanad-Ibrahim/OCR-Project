# Runtime API Test Pack

This pack targets a running OCR API and reuses PDFs from:

```text
runtime_pdf_test_pack/generated_inputs/
```

Start the API separately:

```powershell
C:\Users\Mohanad\.conda\envs\env311\python.exe -m uvicorn api.app:app --host 127.0.0.1 --port 8000
```

Run:

```powershell
C:\Users\Mohanad\.conda\envs\env311\python.exe runtime_api_test_pack\run_api_runtime_pack.py
```

By default the runner writes compact structural summaries only:

- `generated_results/runtime_api_summary.json`
- `generated_results/RUNTIME_API_SUMMARY.md`

Use `--save-responses` only when you intentionally want full API responses written for debugging.

Generated API runtime results are local-only and ignored by Git.

API-004 note: the public analyze request no longer sends `language`; Arabic/English handling is automatic.
