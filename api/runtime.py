from __future__ import annotations

import asyncio
import json
import logging
from contextlib import asynccontextmanager
from typing import Any

from api.config import APISettings
from api.errors import APIError


logger = logging.getLogger("api.runtime")


class OcrConcurrencyGuard:
    def __init__(self) -> None:
        self._limit: int | None = None
        self._active = 0
        self._lock = asyncio.Lock()

    async def acquire(self, limit: int) -> bool:
        async with self._lock:
            if self._limit != limit:
                self._limit = limit
                self._active = min(self._active, limit)
            if self._active >= limit:
                return False
            self._active += 1
            return True

    async def release(self) -> None:
        async with self._lock:
            self._active = max(0, self._active - 1)

    def snapshot(self) -> dict[str, Any]:
        return {"limit": self._limit, "active": self._active}


OCR_CONCURRENCY_GUARD = OcrConcurrencyGuard()


@asynccontextmanager
async def ocr_request_slot(settings: APISettings):
    acquired = await OCR_CONCURRENCY_GUARD.acquire(settings.max_concurrent_ocr_requests)
    if not acquired:
        raise APIError(
            "service_busy",
            "OCR service is busy. Retry after the current request completes.",
            {"retry": "Retry shortly.", "max_concurrent_ocr_requests": settings.max_concurrent_ocr_requests},
            status_code=503,
        )
    try:
        yield
    finally:
        await OCR_CONCURRENCY_GUARD.release()


def reset_runtime_state_for_tests() -> None:
    OCR_CONCURRENCY_GUARD._limit = None
    OCR_CONCURRENCY_GUARD._active = 0


def build_request_log_record(request, response, duration_ms: float) -> dict[str, Any]:
    state = request.state
    return {
        "request_id": getattr(state, "request_id", None),
        "method": request.method,
        "route": request.url.path,
        "status_code": getattr(response, "status_code", None),
        "duration_ms": round(duration_ms, 2),
        "upload_size_bytes": getattr(state, "upload_size_bytes", None),
        "document_type": getattr(state, "document_type", None),
        "selected_profile": getattr(state, "selected_profile", None),
        "selected_language": getattr(state, "selected_language", None),
        "page_count": getattr(state, "page_count", None),
        "row_count": getattr(state, "row_count", None),
        "document_status": getattr(state, "document_status", None),
        "quality_grade": getattr(state, "quality_grade", None),
        "review_required": getattr(state, "review_required", None),
        "error_code": getattr(state, "error_code", None),
    }


def log_request_record(record: dict[str, Any]) -> None:
    logger.info("api_request %s", json.dumps(record, sort_keys=True, ensure_ascii=False))
