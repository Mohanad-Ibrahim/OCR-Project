from __future__ import annotations

import asyncio

from fastapi import APIRouter, Depends, File, Form, Request, UploadFile

from api.config import API_DISCLAIMER, APISettings
from api.dependencies import get_settings, require_internal_ocr_key
from api.errors import APIError
from api.report_mapper import map_pipeline_result_to_report, report_success_envelope
from api.response_mapper import apply_response_profile, map_pipeline_result_to_public
from api.response_profiles import get_profile
from api.runtime import ocr_request_slot
from api.schemas import ErrorEnvelope, SuccessEnvelope
from api.services.ocr_service import analyze_upload


router = APIRouter(prefix="/api/v1/ocr", tags=["OCR"], dependencies=[Depends(require_internal_ocr_key)])


SUCCESS_EXAMPLE = {
    "success": True,
    "request_id": "ocr-example",
    "api_version": "1.0.0",
    "response_contract_version": "2.0",
    "response_profile": {"name": "report", "version": "1.0"},
    "report": {
        "status": "success",
        "document_type": "image",
        "original_filename": "report.png",
        "pages_count": 1,
        "tests_count": 1,
        "needs_review": False,
        "review_count": 0,
        "tests": [
            {
                "order": 1,
                "row_id": "page-0001-row-0001",
                "page": 1,
                "test_code": "CBC_HGB",
                "name": "Hemoglobin",
                "original_name": "Hemoglobin",
                "value": 13.5,
                "value_raw": "13.5",
                "unit": "g/dL",
                "reference_range": {"raw": "13.0 - 17.0", "min": 13.0, "max": 17.0, "operator": None},
                "flag": None,
                "needs_review": False,
                "review_reasons": [],
            }
        ],
    },
    "error": None,
}

ERROR_EXAMPLE = {
    "success": False,
    "request_id": "ocr-example",
    "api_version": "1.0.0",
    "response_contract_version": "2.0",
    "report": None,
    "error": {"code": "unsupported_file_type", "message": "Only PDF, PNG, JPG, and JPEG files are supported.", "details": {}},
}

ARABIC_SUCCESS_EXAMPLE = {
    **SUCCESS_EXAMPLE,
    "report": {
        **SUCCESS_EXAMPLE["report"],
        "tests": [{**SUCCESS_EXAMPLE["report"]["tests"][0], "original_name": "الهيموغلوبين"}],
    },
}

MIXED_SUCCESS_EXAMPLE = {
    **SUCCESS_EXAMPLE,
    "report": {
        **SUCCESS_EXAMPLE["report"],
        "tests_count": 2,
        "tests": [
            SUCCESS_EXAMPLE["report"]["tests"][0],
            {**SUCCESS_EXAMPLE["report"]["tests"][0], "order": 2, "row_id": "page-0001-row-0002", "name": "Fasting Blood Sugar", "original_name": "سكر الدم الصائم", "unit": "mg/dL"},
        ],
    },
}

INTEGRATION_SUCCESS_EXAMPLE = {
    **SUCCESS_EXAMPLE,
    "response_profile": {"name": "integration", "version": "1.0"},
}

ENCRYPTED_PDF_EXAMPLE = {
    **ERROR_EXAMPLE,
    "error": {"code": "pdf_encrypted", "message": "Encrypted PDF is not supported.", "details": {}},
}

FILE_TOO_LARGE_EXAMPLE = {
    **ERROR_EXAMPLE,
    "error": {"code": "file_too_large", "message": "Uploaded file exceeds the configured size limit.", "details": {}},
}

IMAGE_TOO_LARGE_EXAMPLE = {
    **ERROR_EXAMPLE,
    "error": {"code": "image_pixel_limit_exceeded", "message": "Uploaded image exceeds the configured pixel limit.", "details": {}},
}

PDF_RENDER_TOO_LARGE_EXAMPLE = {
    **ERROR_EXAMPLE,
    "error": {"code": "pdf_render_limit_exceeded", "message": "PDF rendered page dimensions exceed configured limits.", "details": {}},
}

TIMEOUT_EXAMPLE = {
    **ERROR_EXAMPLE,
    "error": {"code": "request_timeout", "message": "OCR request exceeded the configured processing timeout.", "details": {"timeout_seconds": 120.0}},
}

SERVICE_BUSY_EXAMPLE = {
    **ERROR_EXAMPLE,
    "error": {"code": "service_busy", "message": "OCR service is busy. Retry after the current request completes.", "details": {"retry": "Retry shortly."}},
}

OCR_FAILURE_EXAMPLE = {
    **ERROR_EXAMPLE,
    "error": {"code": "ocr_processing_failed", "message": "OCR processing failed.", "details": {}},
}

UNKNOWN_PROFILE_EXAMPLE = {
    **ERROR_EXAMPLE,
    "error": {
        "code": "response_profile_not_found",
        "message": "The requested response profile does not exist.",
        "details": {"profile": "unknown"},
    },
}


@router.post(
    "/analyze",
    response_model=SuccessEnvelope,
    response_model_exclude_none=True,
    responses={
        200: {
            "description": "OCR analysis completed. Inspect report.needs_review and test review_reasons; success does not mean every field is accepted.",
            "content": {
                "application/json": {
                    "examples": {
                        "english_image": {"value": SUCCESS_EXAMPLE},
                        "arabic_image": {"value": ARABIC_SUCCESS_EXAMPLE},
                        "mixed_arabic_english_report": {"value": MIXED_SUCCESS_EXAMPLE},
                        "integration_image": {"value": INTEGRATION_SUCCESS_EXAMPLE},
                        "native_text_pdf": {"value": SUCCESS_EXAMPLE},
                        "multi_page_pdf": {"value": SUCCESS_EXAMPLE},
                        "partial_pdf": {"value": SUCCESS_EXAMPLE},
                        "requires_review": {"value": SUCCESS_EXAMPLE},
                    }
                }
            },
        },
        400: {
            "model": ErrorEnvelope,
            "description": "Invalid request, malformed multipart content, unknown response profile, or encrypted PDF.",
            "content": {
                "application/json": {
                    "examples": {
                        "encrypted_pdf": {"value": ENCRYPTED_PDF_EXAMPLE},
                        "invalid_signature": {"value": ERROR_EXAMPLE},
                        "unknown_profile": {"value": UNKNOWN_PROFILE_EXAMPLE},
                    }
                }
            },
        },
        413: {
            "model": ErrorEnvelope,
            "description": "Upload, image pixel, PDF page, or PDF render resource limit exceeded.",
            "content": {
                "application/json": {
                    "examples": {
                        "file_too_large": {"value": FILE_TOO_LARGE_EXAMPLE},
                        "oversized_image": {"value": IMAGE_TOO_LARGE_EXAMPLE},
                        "oversized_pdf_render": {"value": PDF_RENDER_TOO_LARGE_EXAMPLE},
                    }
                }
            },
        },
        415: {"model": ErrorEnvelope, "description": "Unsupported file type or invalid file signature.", "content": {"application/json": {"examples": {"unsupported_file_type": {"value": ERROR_EXAMPLE}}}}},
        503: {"model": ErrorEnvelope, "description": "OCR dependency is unavailable or all OCR processing slots are busy.", "content": {"application/json": {"examples": {"service_busy": {"value": SERVICE_BUSY_EXAMPLE}}}}},
        504: {"model": ErrorEnvelope, "description": "OCR processing exceeded the configured timeout.", "content": {"application/json": {"examples": {"request_timeout": {"value": TIMEOUT_EXAMPLE}}}}},
        500: {
            "model": ErrorEnvelope,
            "description": "Internal OCR processing failure.",
            "content": {"application/json": {"examples": {"ocr_failure": {"value": OCR_FAILURE_EXAMPLE}}}},
        },
    },
    summary="Analyze an uploaded laboratory report image or PDF",
    description=(
        "Accepts multipart image or PDF uploads and invokes the existing OCR pipeline with automatic Arabic/English handling. "
        "Callers no longer select language. The endpoint is report-category agnostic and does not accept a report-category field; callers retain that classification. The API uses cached lazy OCR model providers when OCR is required; native-text PDFs may avoid OCR model initialization. "
        "Supports English, Arabic, and mixed Arabic/English laboratory reports, native-text PDFs, scanned PDFs, and multi-page PDF provenance. "
        "The default response is an ordered minimal report object. Each test contains name, original_name, value, value_raw, unit, reference_range, flag, needs_review, and review_reasons. "
        "The response_profile field selects a built-in public projection: report, full, compact, or integration. "
        "Report is the default. Integration uses the ordered report contract. Full explicitly returns the detailed debug response. "
        "Diagnostics are returned only with the full profile when include_diagnostics is true. "
        "Uploads are size-bounded, filenames and small form fields are length-bounded, images are pixel-bounded, PDF page count/render dimensions/total rendered pixels are bounded, and OCR processing is guarded by a configurable timeout and concurrency limit. "
        "Native-text PDFs can be processed without initializing PaddleOCR; image, scanned PDF, and OCR-required mixed PDF paths require the OCR dependency. "
        "Source confidence is null for native PDF text. Success status does not guarantee every extracted field is accepted; callers must inspect report.needs_review and each test's review_reasons. "
        f"{API_DISCLAIMER}"
    ),
)
async def analyze(
    request: Request,
    file: UploadFile = File(..., description="PDF, PNG, JPG, or JPEG laboratory report."),
    preprocessing_step: str = Form("enhanced", description="Preprocessing step for image inputs."),
    continue_on_page_error: bool = Form(True, description="Reserved for PDF page error policy; current OCR-008 pipeline isolates page failures."),
    include_diagnostics: bool = Form(False, description="Include compact non-token diagnostics in the response."),
    response_profile: str = Form("report", description="Public response projection. Allowed values: report, full, compact, integration."),
    settings: APISettings = Depends(get_settings),
):
    language = settings.default_language
    request.state.selected_language = language
    request.state.selected_profile = response_profile
    request.state.upload_size_bytes = getattr(file, "size", None)
    for field_name, field_value in {
        "preprocessing_step": preprocessing_step,
        "response_profile": response_profile,
    }.items():
        if len(field_value) > settings.max_multipart_field_chars:
            raise APIError("malformed_multipart", f"Multipart field {field_name} exceeds the configured length limit.")
    profile = get_profile(response_profile)
    try:
        async with ocr_request_slot(settings):
            result = await asyncio.wait_for(
                analyze_upload(
                    file=file,
                    language=language,
                    preprocessing_step=preprocessing_step,
                    continue_on_page_error=continue_on_page_error,
                    include_diagnostics=include_diagnostics,
                    request_id=request.state.request_id,
                    settings=settings,
                ),
                timeout=settings.request_timeout_seconds,
            )
    except asyncio.TimeoutError as exc:
        raise APIError(
            "request_timeout",
            "OCR request exceeded the configured processing timeout.",
            {"timeout_seconds": settings.request_timeout_seconds, "cancellation": "cooperative"},
            status_code=504,
        ) from exc
    if profile.name == "full":
        data = map_pipeline_result_to_public(
            internal=result,
            original_filename=file.filename or "upload",
            language=language,
            include_diagnostics=include_diagnostics,
        )
        request.state.document_type = data["document"]["document_type"]
        request.state.page_count = data["document"]["page_count"]
        request.state.row_count = len(data.get("tests") or [])
        request.state.document_status = data["document"]["status"]
        request.state.quality_grade = (data.get("quality") or {}).get("grade")
        request.state.review_required = (data.get("quality") or {}).get("review_required")
        envelope = {
            "success": True,
            "request_id": request.state.request_id,
            "api_version": settings.version,
            "response_contract_version": settings.response_contract_version,
            "response_profile": {"name": profile.name, "version": profile.version},
            "data": data,
            "error": None,
        }
        return apply_response_profile(envelope, profile, include_diagnostics=include_diagnostics)

    report = map_pipeline_result_to_report(internal=result, original_filename=file.filename or "upload")
    request.state.document_type = report["document_type"]
    request.state.page_count = report["pages_count"]
    request.state.row_count = report["tests_count"]
    request.state.document_status = report["status"]
    request.state.quality_grade = (result.get("document_quality") or {}).get("grade")
    request.state.review_required = report["needs_review"]
    return report_success_envelope(
        request_id=request.state.request_id,
        api_version=settings.version,
        response_contract_version=settings.response_contract_version,
        profile_name=profile.name,
        profile_version=profile.version,
        report=report,
    )
