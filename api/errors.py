from __future__ import annotations

from typing import Any

from fastapi import Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException

from api.config import get_api_settings


ERROR_HTTP_STATUS = {
    "invalid_request": 400,
    "internal_ocr_unauthorized": 401,
    "missing_file": 400,
    "empty_file": 400,
    "unsupported_file_type": 415,
    "invalid_file_signature": 415,
    "file_too_large": 413,
    "invalid_language": 422,
    "invalid_preprocessing_step": 422,
    "invalid_image": 415,
    "invalid_pdf": 415,
    "pdf_encrypted": 400,
    "pdf_password_required": 400,
    "pdf_page_limit_exceeded": 413,
    "pdf_resource_limit_exceeded": 413,
    "image_pixel_limit_exceeded": 413,
    "pdf_render_limit_exceeded": 413,
    "filename_too_long": 413,
    "request_timeout": 504,
    "service_busy": 503,
    "malformed_multipart": 400,
    "dependency_not_ready": 503,
    "ocr_dependency_unavailable": 503,
    "ocr_processing_failed": 500,
    "no_table_detected": 422,
    "partial_processing": 200,
    "request_cancelled": 499,
    "internal_error": 500,
    "response_profile_not_found": 400,
}


class APIError(Exception):
    def __init__(self, code: str, message: str, details: dict[str, Any] | None = None, status_code: int | None = None):
        super().__init__(message)
        self.code = code
        self.message = message
        self.details = details or {}
        self.status_code = status_code or ERROR_HTTP_STATUS.get(code, 500)


def error_envelope(request: Request, code: str, message: str, details: dict[str, Any] | None = None) -> dict[str, Any]:
    settings = get_api_settings()
    request.state.error_code = code
    return {
        "success": False,
        "request_id": getattr(request.state, "request_id", None),
        "api_version": settings.version,
        "response_contract_version": settings.response_contract_version,
        "report": None,
        "error": {
            "code": code,
            "message": message,
            "details": details or {},
        },
    }


def api_error_response(request: Request, error: APIError) -> JSONResponse:
    return JSONResponse(
        status_code=error.status_code,
        content=error_envelope(request, error.code, error.message, error.details),
        headers={"X-Request-ID": getattr(request.state, "request_id", "")},
    )


async def api_error_handler(request: Request, exc: APIError) -> JSONResponse:
    return api_error_response(request, exc)


async def validation_error_handler(request: Request, exc: RequestValidationError) -> JSONResponse:
    fields = []
    for item in exc.errors():
        loc = item.get("loc") or []
        fields.append({"field": ".".join(str(part) for part in loc), "message": item.get("msg", "Invalid value.")})
    return api_error_response(
        request,
        APIError("invalid_request", "Request validation failed.", {"fields": fields}, status_code=422),
    )


async def http_error_handler(request: Request, exc: StarletteHTTPException) -> JSONResponse:
    code = "invalid_request" if exc.status_code < 500 else "internal_error"
    return api_error_response(request, APIError(code, str(exc.detail), status_code=exc.status_code))


async def unexpected_error_handler(request: Request, exc: Exception) -> JSONResponse:
    return api_error_response(request, APIError("internal_error", "An internal server error occurred."))
