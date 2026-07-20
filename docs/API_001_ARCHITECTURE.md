# API-001 Architecture

## Package Structure

The FastAPI application lives under `api/` and is imported as `api.app:app`.

- `api/app.py`: application factory surface, metadata, middleware, CORS, exception handlers, routers.
- `api/config.py`: deterministic API settings and environment parsing.
- `api/errors.py`: stable API error codes and envelope handlers.
- `api/middleware.py`: request ID middleware.
- `api/schemas.py`: Pydantic response schemas.
- `api/response_mapper.py`: internal OCR result to public API contract mapping.
- `api/services/ocr_service.py`: upload validation, request workspace, pipeline invocation.
- `api/routes/health.py`: liveness, readiness, info.
- `api/routes/ocr.py`: versioned analyze endpoint.

## Request Lifecycle

API upload -> isolated request workspace -> production `pipeline.run_pipeline` -> response mapper -> cleanup -> envelope response.

Each request receives a safe request ID. Incoming `X-Request-ID` is preserved only if it matches a conservative safe pattern; otherwise a UUID-based ID is generated.

## Request Workspace

Uploads are read with a configured size cap and written only under a collision-safe temporary request directory. Filenames are sanitized with `Path(filename).name` and a conservative character allowlist. Temporary workspaces are deleted after success and failure.

Public responses do not expose request workspace paths or server absolute paths.

## Pipeline Boundary

The API service calls the existing production `pipeline.run_pipeline(AppSettings, ocr=...)`. It does not duplicate OCR recognition, PDF orchestration, row reconstruction, validation, or quality scoring.

OCR engine initialization is lazy. Health, readiness, info, and OpenAPI generation do not initialize PaddleOCR.

## Image And PDF Processing

Upload validation checks extension, MIME plausibility, content signature, image decoding, PDF parser validation, encrypted PDFs, PDF page limits, and configured upload size.

Images require OCR. Native-text PDFs can run without PaddleOCR when the PDF classifier does not detect scanned pages. Scanned images and scanned PDF pages initialize PaddleOCR lazily.

## Response Mapping

`api/response_mapper.py` produces the fixed v1 public contract:

- document summary
- document quality
- pages
- tests
- review queue
- warnings

It preserves Arabic original names separately from canonical English names, keeps raw and normalized values separate, retains page provenance and source type, and omits massive raw token arrays by default.

## Exception Handling

Custom API errors, FastAPI validation errors, Starlette HTTP errors, and unexpected exceptions use the same response envelope. Stack traces are never returned.

## CORS

CORS origins are configured by `API_CORS_ORIGINS`. Defaults do not allow every origin with credentials. Local development can use:

```text
API_CORS_ORIGINS=http://localhost:3000,http://127.0.0.1:3000
```

## Security And Privacy

The API logs no uploaded contents, OCR tokens, patient names, raw report text, or medical values by default. The public response excludes internal server paths.

## Limitations

API-001 provides a fixed v1 response contract only. Configurable response profiles are deferred to API-002. Authentication, database storage, queues, diagnosis, KBS, and frontend work are out of scope.

