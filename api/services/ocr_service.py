from __future__ import annotations

import importlib.util
import logging
import re
import shutil
import tempfile
from pathlib import Path
from typing import Any
from uuid import uuid4

import cv2
import numpy as np
from fastapi import UploadFile

from api.config import APISettings
from api.errors import APIError
from config.settings import AppSettings
from input.pdf_loader import PdfProcessingError, classify_pdf_page, open_validated_pdf, validate_pdf_input
from fine_deskew import save_fine_deskew_artifacts
from perspective import save_perspective_artifacts
from ocr.model_provider import MODEL_PROVIDER, get_ocr_model
from pipeline import run_pipeline
from visualization.layout_debug import generate_layout_debug


PDF_SIGNATURE = b"%PDF-"
PNG_SIGNATURE = b"\x89PNG\r\n\x1a\n"
JPEG_SIGNATURES = (b"\xff\xd8\xff",)
_OCR_ENGINES = MODEL_PROVIDER._engines
LOGGER = logging.getLogger(__name__)


def sanitize_filename(filename: str) -> str:
    name = Path(filename).name.strip().replace("\x00", "")
    name = re.sub(r"[^A-Za-z0-9._-]+", "_", name)
    return name or f"upload-{uuid4().hex}"


def extension_for(filename: str) -> str:
    return Path(filename).suffix.lower()


async def read_upload_bounded(file: UploadFile, max_bytes: int) -> bytes:
    chunks = []
    total = 0
    while True:
        chunk = await file.read(1024 * 1024)
        if not chunk:
            break
        total += len(chunk)
        if total > max_bytes:
            raise APIError("file_too_large", "Uploaded file exceeds the configured size limit.", {"max_upload_bytes": max_bytes})
        chunks.append(chunk)
    return b"".join(chunks)


def detect_content_type(data: bytes) -> str:
    if data.startswith(PDF_SIGNATURE):
        return "pdf"
    if data.startswith(PNG_SIGNATURE):
        return "image"
    if any(data.startswith(signature) for signature in JPEG_SIGNATURES):
        return "image"
    return "unknown"


def validate_image_bytes(data: bytes, settings: APISettings) -> None:
    try:
        image = cv2.imdecode(np.frombuffer(data, dtype=np.uint8), cv2.IMREAD_UNCHANGED)
    except cv2.error as exc:
        raise APIError("invalid_image", "Uploaded image could not be decoded safely.", {"error_type": type(exc).__name__}) from exc
    if image is None or image.size == 0:
        raise APIError("invalid_image", "Uploaded image could not be decoded safely.")
    height, width = image.shape[:2]
    pixels = int(width) * int(height)
    if pixels > settings.max_image_pixels:
        raise APIError(
            "image_pixel_limit_exceeded",
            "Uploaded image exceeds the configured pixel limit.",
            {"width": int(width), "height": int(height), "pixels": pixels, "max_image_pixels": settings.max_image_pixels},
        )


def map_pdf_error(exc: PdfProcessingError) -> APIError:
    code_map = {
        "invalid_pdf": "invalid_pdf",
        "pdf_parse_failed": "invalid_pdf",
        "pdf_encrypted": "pdf_encrypted",
        "pdf_password_required": "pdf_password_required",
        "pdf_page_limit_exceeded": "pdf_page_limit_exceeded",
        "pdf_resource_limit_exceeded": "pdf_render_limit_exceeded",
    }
    return APIError(code_map.get(exc.code, "invalid_pdf"), str(exc), exc.details)


def validate_parameters(language: str, preprocessing_step: str, settings: APISettings) -> None:
    if len(language) > settings.max_multipart_field_chars or len(preprocessing_step) > settings.max_multipart_field_chars:
        raise APIError("malformed_multipart", "Multipart form field value is too large.")
    if language not in settings.allowed_languages:
        raise APIError("invalid_language", "Unsupported language. Use 'en' or 'ar'.", {"allowed_languages": list(settings.allowed_languages)}, status_code=422)
    if preprocessing_step not in settings.allowed_preprocessing_steps:
        raise APIError(
            "invalid_preprocessing_step",
            "Unsupported preprocessing step.",
            {"allowed_preprocessing_steps": list(settings.allowed_preprocessing_steps)},
            status_code=422,
        )


def page_infos_for_pdf(path: Path, app_settings: AppSettings) -> list[dict[str, Any]]:
    mapped_error = None
    try:
        validate_pdf_input(path, app_settings)
        with open_validated_pdf(path, app_settings) as doc:
            infos = []
            limits = {
                "render_dpi": int(app_settings.pdf_render_dpi),
                "max_width": int(app_settings.pdf_max_rendered_width),
                "max_height": int(app_settings.pdf_max_rendered_height),
                "max_pixels": int(app_settings.pdf_max_rendered_pixels),
                "max_total_pixels": int(app_settings.pdf_max_total_rendered_pixels),
            }
            total_pixels = 0
            for index, page in enumerate(doc):
                zoom = limits["render_dpi"] / 72
                width = int(page.rect.width * zoom)
                height = int(page.rect.height * zoom)
                pixels = width * height
                if width > limits["max_width"] or height > limits["max_height"] or pixels > limits["max_pixels"]:
                    raise PdfProcessingError(
                        "pdf_resource_limit_exceeded",
                        "PDF rendered page dimensions exceed configured limits.",
                        {"page_number": index + 1, "width": width, "height": height, "pixels": pixels, **limits},
                    )
                total_pixels += pixels
                if total_pixels > limits["max_total_pixels"]:
                    raise PdfProcessingError(
                        "pdf_resource_limit_exceeded",
                        "PDF total rendered pixels exceed configured limits.",
                        {"page_number": index + 1, "total_pixels": total_pixels, **limits},
                    )
                infos.append(classify_pdf_page(page, index + 1))
            return infos
    except PdfProcessingError as exc:
        mapped_error = map_pdf_error(exc)

    raise mapped_error


def requires_ocr(content_type: str, page_infos: list[dict[str, Any]] | None = None) -> bool:
    if content_type == "image":
        return True
    return any(page.get("classification") == "scanned_image" for page in (page_infos or []))


def get_ocr_engine(language: str, app_settings: AppSettings):
    if importlib.util.find_spec("paddleocr") is None:
        raise APIError("ocr_dependency_unavailable", "PaddleOCR is required for scanned image processing.", status_code=503)
    return get_ocr_model(app_settings, language=language)


async def prepare_upload(file: UploadFile, settings: APISettings) -> tuple[str, bytes, str, str]:
    filename = file.filename
    if not filename:
        raise APIError("missing_file", "No upload filename was provided.")
    if "\x00" in filename:
        raise APIError("invalid_request", "Upload filename contains a null byte.")
    if len(filename) > settings.max_filename_chars:
        raise APIError("filename_too_long", "Upload filename exceeds the configured length limit.", {"max_filename_chars": settings.max_filename_chars})
    safe_name = sanitize_filename(filename)
    ext = extension_for(safe_name)
    if ext not in settings.supported_extensions:
        raise APIError("unsupported_file_type", "Only PDF, PNG, JPG, and JPEG files are supported.", {"extension": ext})
    if file.content_type and file.content_type not in settings.allowed_mime_types:
        raise APIError("unsupported_file_type", "Upload MIME type is not supported.", {"content_type": file.content_type})
    data = await read_upload_bounded(file, settings.max_upload_bytes)
    if not data:
        raise APIError("empty_file", "Uploaded file is empty.")
    content_type = detect_content_type(data)
    if content_type == "unknown":
        raise APIError("invalid_file_signature", "Uploaded file signature does not match a supported PDF, PNG, JPG, or JPEG file.")
    if ext == ".pdf" and content_type != "pdf":
        raise APIError("invalid_file_signature", "PDF extension does not match PDF file signature.")
    if ext in settings.allowed_image_extensions and content_type != "image":
        raise APIError("invalid_file_signature", "Image extension does not match image file signature.")
    if content_type == "image":
        validate_image_bytes(data, settings)
    return safe_name, data, ext, content_type


async def analyze_upload(
    *,
    file: UploadFile,
    language: str = "auto",
    preprocessing_step: str,
    continue_on_page_error: bool,
    include_diagnostics: bool,
    request_id: str,
    settings: APISettings,
) -> dict[str, Any]:
    validate_parameters(language, preprocessing_step, settings)
    safe_name, data, _ext, content_type = await prepare_upload(file, settings)
    temp_kwargs = {"prefix": f"{request_id}-"}
    if settings.request_temp_root is not None:
        settings.request_temp_root.mkdir(parents=True, exist_ok=True)
        temp_kwargs["dir"] = str(settings.request_temp_root)
    try:
        with tempfile.TemporaryDirectory(**temp_kwargs) as workspace_name:
            workspace = Path(workspace_name)
            input_path = workspace / safe_name
            output_dir = workspace / "output"
            input_path.write_bytes(data)
            app_settings = AppSettings(
                image_path=str(input_path),
                output_dir=str(output_dir),
                device=settings.ocr_device,
                paddle_lang="ar" if language == "auto" else language,
                preprocessing_step=preprocessing_step,
                use_preprocessing=content_type == "image",
                pdf_max_page_count=settings.max_pdf_pages,
                pdf_render_dpi=settings.pdf_render_dpi,
                pdf_max_rendered_width=settings.pdf_max_rendered_width,
                pdf_max_rendered_height=settings.pdf_max_rendered_height,
                pdf_max_rendered_pixels=settings.pdf_max_rendered_pixels,
                pdf_max_total_rendered_pixels=settings.pdf_max_total_rendered_pixels,
                save_debug_images=settings.save_debug_images,
            )
            page_infos = page_infos_for_pdf(input_path, app_settings) if content_type == "pdf" else []
            ocr_engine = get_ocr_engine(language, app_settings) if requires_ocr(content_type, page_infos) else None
            pipeline_error = None
            layout_debug_sink: dict[str, Any] | None = (
                {}
                if settings.layout_debug_enabled or settings.fine_deskew_save_images or settings.perspective_save_images
                else None
            )
            try:
                result = run_pipeline(app_settings, ocr=ocr_engine, debug_sink=layout_debug_sink)
            except PdfProcessingError as exc:
                pipeline_error = map_pdf_error(exc)
            except RuntimeError as exc:
                LOGGER.exception("OCR pipeline failed for request %s", request_id)
                message = str(exc)
                if "No tokens extracted" in message:
                    raise APIError("no_table_detected", "No table rows could be detected in the uploaded document.") from exc
                raise APIError("ocr_processing_failed", "OCR processing failed.", {"error_type": type(exc).__name__}) from exc
            if pipeline_error is not None:
                raise pipeline_error

            if layout_debug_sink is not None and layout_debug_sink.get("layout_image") is not None:
                try:
                    debug_dir = generate_layout_debug(
                        request_id=request_id,
                        original_filename=safe_name,
                        debug_sink=layout_debug_sink,
                        output_root=settings.layout_debug_dir,
                    )
                    LOGGER.info("Layout debug artifacts written for request %s at %s", request_id, debug_dir)
                except Exception:
                    LOGGER.exception("Layout debug artifact generation failed for request %s", request_id)

            if layout_debug_sink is not None and layout_debug_sink.get("pages"):
                # PDFs have no single overall raster -- every rendered page gets
                # its own directory (request_id-pageNNNN) so a multi-page
                # document can never have one page's artifacts overwrite
                # another's.
                for page_sink in layout_debug_sink["pages"]:
                    page_number = page_sink.get("page_number")
                    page_request_id = f"{request_id}-page{page_number:04d}"
                    try:
                        debug_dir = generate_layout_debug(
                            request_id=page_request_id,
                            original_filename=safe_name,
                            debug_sink=page_sink,
                            output_root=settings.layout_debug_dir,
                        )
                        LOGGER.info("Layout debug artifacts written for request %s at %s", page_request_id, debug_dir)
                    except Exception:
                        LOGGER.exception("Layout debug artifact generation failed for request %s", page_request_id)

            if (
                settings.fine_deskew_save_images
                and layout_debug_sink is not None
                and layout_debug_sink.get("fine_deskew") is not None
            ):
                try:
                    artifacts = save_fine_deskew_artifacts(
                        request_id=request_id,
                        original_filename=safe_name,
                        deskew_result=layout_debug_sink["fine_deskew"],
                        output_root=settings.fine_deskew_output_dir,
                    )
                    LOGGER.info(
                        "Fine deskew artifacts written for request %s: corrected=%s debug_dir=%s",
                        request_id,
                        artifacts.get("corrected_image"),
                        artifacts.get("debug_dir"),
                    )
                except Exception:
                    LOGGER.exception("Fine deskew artifact generation failed for request %s", request_id)

            if (
                settings.perspective_save_images
                and layout_debug_sink is not None
                and layout_debug_sink.get("perspective") is not None
            ):
                try:
                    artifacts = save_perspective_artifacts(
                        request_id=request_id,
                        original_filename=safe_name,
                        perspective_result=layout_debug_sink["perspective"],
                        output_root=settings.perspective_output_dir,
                    )
                    LOGGER.info(
                        "Perspective correction artifacts written for request %s: selected=%s debug_dir=%s",
                        request_id,
                        artifacts.get("selected_ocr_input"),
                        artifacts.get("debug_dir"),
                    )
                except Exception:
                    LOGGER.exception("Perspective correction artifact generation failed for request %s", request_id)

            if settings.save_debug_images:
                annotated_names = ("annotated_columns.png", "annotated_rows.png", "annotated_columns_and_rows.png")
                try:
                    existing = [name for name in annotated_names if (output_dir / name).exists()]
                    if existing:
                        debug_images_dir = settings.debug_images_output_dir / request_id
                        debug_images_dir.mkdir(parents=True, exist_ok=True)
                        for name in existing:
                            shutil.copy2(output_dir / name, debug_images_dir / name)
                        LOGGER.info(
                            "Debug images persisted for request %s at %s (%d file(s))",
                            request_id,
                            debug_images_dir,
                            len(existing),
                        )
                except Exception:
                    LOGGER.exception("Debug image persistence failed for request %s", request_id)

                # Every rendered PDF page gets its own persisted subdirectory
                # (request_id-pageNNNN) so a multi-page document's annotated
                # images can never overwrite one another.
                try:
                    pdf_pages_dir = output_dir / "pdf_pages"
                    if pdf_pages_dir.is_dir():
                        for page_dir in sorted(pdf_pages_dir.glob("page_*")):
                            existing = [name for name in annotated_names if (page_dir / name).exists()]
                            if not existing:
                                continue
                            page_debug_dir = settings.debug_images_output_dir / f"{request_id}-{page_dir.name}"
                            page_debug_dir.mkdir(parents=True, exist_ok=True)
                            for name in existing:
                                shutil.copy2(page_dir / name, page_debug_dir / name)
                            LOGGER.info(
                                "Debug images persisted for request %s %s at %s (%d file(s))",
                                request_id,
                                page_dir.name,
                                page_debug_dir,
                                len(existing),
                            )
                except Exception:
                    LOGGER.exception("PDF page debug image persistence failed for request %s", request_id)

            if not include_diagnostics:
                result = dict(result)
                result.pop("ocr_input_path", None)
            return result
    finally:
        try:
            await file.close()
        except Exception:
            pass
