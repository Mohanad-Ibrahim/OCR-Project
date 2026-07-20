from __future__ import annotations

import re
import time
import uuid

from starlette.middleware.base import BaseHTTPMiddleware

from api.runtime import build_request_log_record, log_request_record


REQUEST_ID_PATTERN = re.compile(r"^[A-Za-z0-9_.:-]{1,80}$")


def safe_request_id(value: str | None) -> str:
    if value and REQUEST_ID_PATTERN.fullmatch(value):
        return value
    return f"ocr-{uuid.uuid4().hex}"


class RequestIDMiddleware(BaseHTTPMiddleware):
    async def dispatch(self, request, call_next):
        request_id = safe_request_id(request.headers.get("X-Request-ID"))
        request.state.request_id = request_id
        started = time.perf_counter()
        response = await call_next(request)
        duration_ms = (time.perf_counter() - started) * 1000
        response.headers["X-Request-ID"] = request_id
        response.headers["X-Processing-Time-Ms"] = str(round(duration_ms, 2))
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["Referrer-Policy"] = "no-referrer"
        if request.url.path == "/api/v1/ocr/analyze":
            response.headers["Cache-Control"] = "no-store"
        log_request_record(build_request_log_record(request, response, duration_ms))
        return response
