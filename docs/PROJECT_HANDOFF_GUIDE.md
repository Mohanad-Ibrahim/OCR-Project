# Project Handoff Guide

## Scope

This OCR project exposes a FastAPI service for extracting structured laboratory rows from images and PDFs. It supports automatic Arabic/English handling, native PDF text extraction, scanned PDF OCR, response profiles, confidence/quality scoring, and review metadata.

It does not implement medical diagnosis, KBS decisions, frontend, database, authentication, queues, cloud deployment, or Docker.

## Supported Entry Point

Use:

```powershell
python -m uvicorn api.app:app --host 127.0.0.1 --port 8000
```

Do not use root `api.py` for new integrations. It is legacy and initializes PaddleOCR eagerly.

## Environment

Use Python 3.11. Confirmed local executable example:

```powershell
C:\Users\Mohanad\.conda\envs\env311\python.exe
```

Generic setup:

```powershell
conda create -n env311 python=3.11
conda activate env311
python -m pip install -r requirements.txt
python -m pip install -r requirements-dev.txt
```

## Startup And Verification

Run:

```powershell
python scripts\check_api_runtime.py
python scripts\validate_medical_registry.py
python scripts\export_openapi.py --check
python -m pytest tests\unit -q
```

These checks are deterministic and should not initialize PaddleOCR.

GitHub readiness:

```powershell
python scripts\check_git_readiness.py
git status --short
```

Image files, generated datasets, runtime outputs, local `.env`, Python caches, and debug images are intentionally excluded from Git. `artifacts/openapi.json` and `.env.example` remain committed.

## Runtime Manual QA

Start the API, open Swagger, and test:

- `/health`
- `/api/v1/health/ready`
- `/api/v1/info`
- `/api/v1/response-profiles`
- `/api/v1/ocr/analyze`

Runtime packs:

- `runtime_pdf_test_pack/README.md`
- `runtime_api_test_pack/README.md`

These are manual and may initialize PaddleOCR depending on scanned cases.

Generated runtime inputs and outputs are ignored and should be regenerated locally by the pack scripts.

## Ownership Boundaries

Safe integration areas:

- `config/api_response_profiles/`
- `medical_registry/tests.v1.json`
- `.env.example` copied to local `.env`
- Consumer backend API client code outside this repository

High-risk areas:

- `layout/`
- `preprocessing.py`
- `input/pdf_loader.py`
- `ocr/`
- `quality/`
- `pipeline.py`

Run the full unit suite after any high-risk change.

## Known Limitations

- OCR accuracy depends on scan quality, automatic language handling limits, and report layout.
- Timeout is cooperative and does not hard-kill CPU-bound OCR.
- Built-in response profiles only are supported.
- Intermediate preprocessing images are not saved unless local `SAVE_DEBUG_IMAGES=true` is explicitly enabled.
- No production auth, storage, queue, or deployment layer is included.

## Primary Reference

Use the root `README.md` as the primary handoff document.

Supporting final guides:

- `docs/CPU_GPU_CONFIGURATION_GUIDE.md`
- `docs/FINAL_RESPONSE_CUSTOMIZATION_GUIDE.md`
