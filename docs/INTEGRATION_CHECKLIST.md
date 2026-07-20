# Integration Checklist

## Environment

- Create a Python 3.11 environment.
- Activate the environment.
- Install `requirements.txt`.
- Install `requirements-dev.txt` for tests.
- Verify imports with `python -c "import fastapi, uvicorn, cv2, numpy, paddleocr; import fitz; print('Dependencies OK')"`.

## Configuration

- Copy `.env.example` to a local `.env` if needed.
- Review upload, PDF, timeout, concurrency, and CORS limits.
- Keep CORS origins explicit.
- Do not add Docker for this handoff.

## Static Validation

- Run `python scripts\validate_medical_registry.py`.
- Run `python scripts\check_api_runtime.py`.
- Run `python scripts\check_git_readiness.py`.
- Run `python scripts\export_openapi.py --check`.
- Run `python -m pytest tests\unit -q`.

## API Startup

- Start with `python -m uvicorn api.app:app --host 127.0.0.1 --port 8000`.
- Open `http://127.0.0.1:8000/health`.
- Open `http://127.0.0.1:8000/api/v1/health/ready`.
- Open `http://127.0.0.1:8000/docs`.

## Swagger Manual Test

- Expand `POST /api/v1/ocr/analyze`.
- Upload a native English PDF.
- Do not set a `language` field.
- Use the default `response_profile=report`.
- Execute and record `X-Request-ID`.
- Upload a scanned Arabic PDF.
- Execute without a `language` field.
- Inspect `report.needs_review` and each test's `review_reasons`.
- Repeat with `response_profile=full` only when detailed debug evidence is needed.

## Backend Integration

- Send multipart uploads to `/api/v1/ocr/analyze`.
- Prefer the default `report` response for backend handoff.
- Preserve `request_id` in logs.
- Branch on HTTP status and `error.code`.
- Treat `success=true` as structural API success, not clinical approval.
- Route low-confidence or review-required rows to a human.
- Store only confirmed values.
- Preserve the medical disclaimer in downstream docs/UI.

## Final Handoff

- Share root `README.md`.
- Share `docs/CPU_GPU_CONFIGURATION_GUIDE.md`.
- Share `docs/FINAL_RESPONSE_CUSTOMIZATION_GUIDE.md`.
- Share `docs/PROJECT_HANDOFF_GUIDE.md`.
- Share `docs/DEVELOPER_CUSTOMIZATION_GUIDE.md`.
- Share `docs/API_003_SECURITY_AND_LIMITS.md`.
- Share `artifacts/openapi.json`.
- Confirm generated images, runtime outputs, local `.env`, and caches are not committed.
- Confirm no Docker, auth, database, frontend, KBS, diagnosis, queues, or deployment work was added.
