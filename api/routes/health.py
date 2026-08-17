from __future__ import annotations

import importlib.util

from fastapi import APIRouter, Depends

from api.config import API_DISCLAIMER, APISettings
from api.dependencies import get_settings
from api.response_profiles import profile_status
from ocr.model_provider import model_provider_status
from medical_registry.loader import get_default_registry


router = APIRouter(tags=["Health"])
service_router = APIRouter(prefix="/api/v1", tags=["Service"])


@router.get("/health", summary="Liveness check")
def health(settings: APISettings = Depends(get_settings)):
    return {"status": "ok", "service": "medical-laboratory-ocr-api", "version": settings.version, "device": settings.ocr_device}


@service_router.get("/health/ready", summary="Readiness check")
def ready(settings: APISettings = Depends(get_settings)):
    registry_status = {"status": "available"}
    try:
        get_default_registry()
    except Exception as exc:
        registry_status = {"status": "unavailable", "error_type": type(exc).__name__}
    checks = {
        "configuration": {"status": "ok"},
        "pymupdf": {"status": "available" if importlib.util.find_spec("pymupdf") else "unavailable"},
        "paddleocr": model_provider_status(),
        "medical_registry": registry_status,
        "response_profiles": profile_status(),
    }
    status = "ready" if checks["configuration"]["status"] == "ok" and checks["medical_registry"]["status"] == "available" else "not_ready"
    return {"status": status, "checks": checks}


@service_router.get("/info", summary="Service capabilities")
def info(settings: APISettings = Depends(get_settings)):
    return {
        "api_version": settings.version,
        "response_contract_version": settings.response_contract_version,
        "supported_file_extensions": list(settings.supported_extensions),
        "supported_mime_types": list(settings.allowed_mime_types),
        "supported_languages": list(settings.allowed_languages),
        "default_language": settings.default_language,
        "maximum_upload_size": settings.max_upload_bytes,
        "maximum_pdf_pages": settings.max_pdf_pages,
        "request_timeout_seconds": settings.request_timeout_seconds,
        "maximum_concurrent_ocr_requests": settings.max_concurrent_ocr_requests,
        "maximum_image_pixels": settings.max_image_pixels,
        "pdf_render_limits": {
            "render_dpi": settings.pdf_render_dpi,
            "max_rendered_width": settings.pdf_max_rendered_width,
            "max_rendered_height": settings.pdf_max_rendered_height,
            "max_rendered_pixels": settings.pdf_max_rendered_pixels,
            "max_total_rendered_pixels": settings.pdf_max_total_rendered_pixels,
        },
        "supported_document_types": ["image", "pdf"],
        "medical_disclaimer": API_DISCLAIMER,
    }
