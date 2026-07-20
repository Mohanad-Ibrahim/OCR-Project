# API-003 Security And Limits

## Runtime Startup

Use the OCR environment:

```powershell
C:\Users\Mohanad\.conda\envs\env311\python.exe -m uvicorn api.app:app --host 127.0.0.1 --port 8000
```

Startup imports `api.app:app`, validates built-in response profiles, registers routes and middleware, and does not initialize PaddleOCR. PaddleOCR is created lazily only when an image, scanned PDF, or OCR-required mixed PDF needs OCR.

## Upload Limits

`API_MAX_UPLOAD_BYTES` bounds uploaded bytes while streaming from the multipart body. Default: `20971520` bytes.

Oversized uploads return `file_too_large` with HTTP 413.

## Image Limits

`API_MAX_IMAGE_PIXELS` bounds decoded image dimensions before OCR. Default: `20000000` pixels.

Invalid or truncated images are rejected as `invalid_image`. Oversized decoded images return `image_pixel_limit_exceeded` with HTTP 413.

Uploaded bytes are preserved in the request workspace. The API does not expose EXIF metadata in responses and does not add image enhancement behavior.

## PDF Limits

PDF handling uses the existing PDF loader validation:

- `API_MAX_PDF_PAGES`: default `25`
- `API_PDF_RENDER_DPI`: default `200`
- `API_PDF_MAX_RENDERED_WIDTH`: default `2200`
- `API_PDF_MAX_RENDERED_HEIGHT`: default `3000`
- `API_PDF_MAX_RENDERED_PIXELS`: default `4500000`
- `API_PDF_MAX_TOTAL_RENDERED_PIXELS`: default `30000000`

Encrypted or password-protected PDFs are rejected. Malformed PDFs fail with stable PDF errors. Native-text extraction remains preferred and can run without PaddleOCR; scanned pages require the OCR dependency.

## Timeout

`API_REQUEST_TIMEOUT_SECONDS` bounds the OCR request wait time. Default: `120`.

Timed-out requests return `request_timeout` with HTTP 504. The timeout is cooperative. If CPU-bound OCR work is executing in a library call, the HTTP request stops waiting but unsafe thread termination is not attempted.

## Concurrency

`API_MAX_CONCURRENT_OCR_REQUESTS` bounds concurrent OCR analysis requests. Default: `1`, suitable for CPU-only usage.

Excess OCR requests return `service_busy` with HTTP 503 before OCR initialization. Health, readiness, info, and profile endpoints remain available while OCR slots are full.

## Temp Workspace

Each request uses an isolated temporary directory. The workspace is removed on success and normal failure. Timeout uses cooperative cancellation and avoids unsafe deletion claims for CPU-bound work that may still be active.

## Dependency Readiness

Readiness reports dependency state without initializing OCR models:

- PyMuPDF: available or unavailable
- PaddleOCR: unavailable, available_not_initialized, or initialized
- medical registry: available or unavailable
- response profiles: status, count, and default profile

## Request IDs

Every response includes `X-Request-ID`. Caller-supplied IDs are accepted only if they match the safe request ID pattern; otherwise the API generates one.

## Logging And Privacy

Request logging records operational metadata only: request ID, route, status code, duration, upload size, document type, selected response profile, internal language mode, page and row counts, document status, quality grade, review flag, and error code.

It does not log raw OCR tokens, full extracted report text, uploaded bytes, patient identifiers, absolute temp paths, or stack traces in normal responses.

## CORS

Default origins are explicit localhost development origins:

- `http://localhost:3000`
- `http://127.0.0.1:3000`

Wildcard origins are rejected at startup. Credentials are disabled. `X-Request-ID` and `X-Processing-Time-Ms` are exposed to browsers.

## Response Headers

Responses include:

- `X-Request-ID`
- `X-Processing-Time-Ms`
- `X-Content-Type-Options: nosniff`
- `Referrer-Policy: no-referrer`
- `Cache-Control: no-store` for OCR responses

No strict Content-Security-Policy is added because it can break Swagger UI assets.

## Failure Behavior

Stable API-003 errors include:

- `image_pixel_limit_exceeded`
- `pdf_render_limit_exceeded`
- `filename_too_long`
- `request_timeout`
- `service_busy`
- `malformed_multipart`
- `dependency_not_ready`

Existing API-001/API-002 errors remain available.

## Limitations

The API does not implement authentication, database storage, queues, cloud storage, frontend, diagnosis, KBS, or deployment infrastructure in API-003.
