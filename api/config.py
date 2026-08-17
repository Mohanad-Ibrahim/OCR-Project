from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import urlparse


API_DISCLAIMER = "This service extracts structured laboratory data and does not provide medical diagnosis or treatment advice."


def _csv_env(name: str, default: tuple[str, ...]) -> tuple[str, ...]:
    value = os.getenv(name)
    if not value:
        return default
    return tuple(item.strip() for item in value.split(",") if item.strip())


def _positive_int_env(name: str, default: int) -> int:
    return int(os.getenv(name, str(default)))


def _positive_float_env(name: str, default: float) -> float:
    return float(os.getenv(name, str(default)))


def _optional_path_env(name: str) -> Path | None:
    value = os.getenv(name, "").strip()
    return Path(value) if value else None


def _bool_env(name: str, default: bool) -> bool:
    value = os.getenv(name)
    if value is None:
        return default
    return value.strip().lower() in {"1", "true", "yes", "on"}


def _validate_cors_origins(origins: tuple[str, ...]) -> None:
    for origin in origins:
        parsed = urlparse(origin)
        if origin == "*" or parsed.scheme not in {"http", "https"} or not parsed.netloc:
            raise ValueError(f"Invalid API_CORS_ORIGINS entry: {origin!r}")


@dataclass(frozen=True)
class APISettings:
    title: str = "Medical Laboratory OCR API"
    version: str = "1.0.0"
    response_contract_version: str = "2.0"
    host: str = os.getenv("API_HOST", "0.0.0.0")
    port: int = int(os.getenv("API_PORT", "8000"))
    ocr_device: str = os.getenv("OCR_DEVICE", "cpu").strip() or "cpu"
    internal_ocr_key: str = os.getenv("INTERNAL_OCR_API_KEY", "").strip()
    max_upload_bytes: int = int(os.getenv("API_MAX_UPLOAD_BYTES", str(20 * 1024 * 1024)))
    max_pdf_pages: int = int(os.getenv("API_MAX_PDF_PAGES", "25"))
    request_timeout_seconds: float = _positive_float_env("API_REQUEST_TIMEOUT_SECONDS", 120.0)
    max_concurrent_ocr_requests: int = _positive_int_env("API_MAX_CONCURRENT_OCR_REQUESTS", 1)
    max_filename_chars: int = _positive_int_env("API_MAX_FILENAME_CHARS", 180)
    max_multipart_field_chars: int = _positive_int_env("API_MAX_MULTIPART_FIELD_CHARS", 64)
    max_image_pixels: int = _positive_int_env("API_MAX_IMAGE_PIXELS", 20_000_000)
    pdf_render_dpi: int = _positive_int_env("API_PDF_RENDER_DPI", 200)
    pdf_max_rendered_width: int = _positive_int_env("API_PDF_MAX_RENDERED_WIDTH", 2200)
    pdf_max_rendered_height: int = _positive_int_env("API_PDF_MAX_RENDERED_HEIGHT", 3000)
    pdf_max_rendered_pixels: int = _positive_int_env("API_PDF_MAX_RENDERED_PIXELS", 4_500_000)
    pdf_max_total_rendered_pixels: int = _positive_int_env("API_PDF_MAX_TOTAL_RENDERED_PIXELS", 30_000_000)
    temp_root: Path | None = _optional_path_env("API_TEMP_ROOT")
    allowed_image_extensions: tuple[str, ...] = (".png", ".jpg", ".jpeg")
    allowed_pdf_extensions: tuple[str, ...] = (".pdf",)
    allowed_mime_types: tuple[str, ...] = ("image/png", "image/jpeg", "application/pdf", "application/octet-stream")
    default_language: str = "auto"
    allowed_languages: tuple[str, ...] = ("auto", "en", "ar")
    default_preprocessing_step: str = "enhanced"
    allowed_preprocessing_steps: tuple[str, ...] = (
        "original",
        "resized_color",
        "gray",
        "shadow_removed",
        "contrast_enhanced",
        "adaptive_threshold",
        "otsu_threshold",
        "sharpened",
        "enhanced",
        "auto",
    )
    diagnostics_default: bool = False
    cors_origins: tuple[str, ...] = _csv_env("API_CORS_ORIGINS", ("http://localhost:3000", "http://127.0.0.1:3000"))
    save_debug_images: bool = os.getenv("SAVE_DEBUG_IMAGES", "").strip().lower() in {"1", "true", "yes", "on"}
    debug_images_output_dir: Path = Path(os.getenv("OCR_DEBUG_IMAGES_DIR", "artifacts/ocr_debug_images").strip() or "artifacts/ocr_debug_images")
    layout_debug_enabled: bool = os.getenv("OCR_LAYOUT_DEBUG_ENABLED", "").strip().lower() in {"1", "true", "yes", "on"}
    layout_debug_dir: Path = Path(os.getenv("OCR_LAYOUT_DEBUG_DIR", "artifacts/ocr_layout_debug").strip() or "artifacts/ocr_layout_debug")
    fine_deskew_save_images: bool = os.getenv("OCR_FINE_DESKEW_SAVE_IMAGES", "").strip().lower() in {"1", "true", "yes", "on"}
    fine_deskew_output_dir: Path = Path(os.getenv("OCR_FINE_DESKEW_OUTPUT_DIR", "artifacts/ocr_fine_deskew").strip() or "artifacts/ocr_fine_deskew")
    perspective_save_images: bool = os.getenv("OCR_PERSPECTIVE_SAVE_IMAGES", "").strip().lower() in {"1", "true", "yes", "on"}
    perspective_output_dir: Path = Path(os.getenv("OCR_PERSPECTIVE_OUTPUT_DIR", "artifacts/ocr_perspective").strip() or "artifacts/ocr_perspective")

    @property
    def supported_extensions(self) -> tuple[str, ...]:
        return self.allowed_image_extensions + self.allowed_pdf_extensions

    @property
    def request_temp_root(self) -> Path | None:
        return self.temp_root


def get_api_settings() -> APISettings:
    settings = APISettings(
        host=os.getenv("API_HOST", "0.0.0.0"),
        port=int(os.getenv("API_PORT", "8000")),
        ocr_device=os.getenv("OCR_DEVICE", "cpu").strip() or "cpu",
        internal_ocr_key=os.getenv("INTERNAL_OCR_API_KEY", "").strip(),
        max_upload_bytes=_positive_int_env("API_MAX_UPLOAD_BYTES", 20 * 1024 * 1024),
        max_pdf_pages=_positive_int_env("API_MAX_PDF_PAGES", 25),
        request_timeout_seconds=_positive_float_env("API_REQUEST_TIMEOUT_SECONDS", 120.0),
        max_concurrent_ocr_requests=_positive_int_env("API_MAX_CONCURRENT_OCR_REQUESTS", 1),
        max_filename_chars=_positive_int_env("API_MAX_FILENAME_CHARS", 180),
        max_multipart_field_chars=_positive_int_env("API_MAX_MULTIPART_FIELD_CHARS", 64),
        max_image_pixels=_positive_int_env("API_MAX_IMAGE_PIXELS", 20_000_000),
        pdf_render_dpi=_positive_int_env("API_PDF_RENDER_DPI", 200),
        pdf_max_rendered_width=_positive_int_env("API_PDF_MAX_RENDERED_WIDTH", 2200),
        pdf_max_rendered_height=_positive_int_env("API_PDF_MAX_RENDERED_HEIGHT", 3000),
        pdf_max_rendered_pixels=_positive_int_env("API_PDF_MAX_RENDERED_PIXELS", 4_500_000),
        pdf_max_total_rendered_pixels=_positive_int_env("API_PDF_MAX_TOTAL_RENDERED_PIXELS", 30_000_000),
        temp_root=_optional_path_env("API_TEMP_ROOT"),
        cors_origins=_csv_env("API_CORS_ORIGINS", ("http://localhost:3000", "http://127.0.0.1:3000")),
        save_debug_images=_bool_env("SAVE_DEBUG_IMAGES", False),
        debug_images_output_dir=Path(os.getenv("OCR_DEBUG_IMAGES_DIR", "artifacts/ocr_debug_images").strip() or "artifacts/ocr_debug_images"),
        layout_debug_enabled=_bool_env("OCR_LAYOUT_DEBUG_ENABLED", False),
        layout_debug_dir=Path(os.getenv("OCR_LAYOUT_DEBUG_DIR", "artifacts/ocr_layout_debug").strip() or "artifacts/ocr_layout_debug"),
        fine_deskew_save_images=_bool_env("OCR_FINE_DESKEW_SAVE_IMAGES", False),
        fine_deskew_output_dir=Path(os.getenv("OCR_FINE_DESKEW_OUTPUT_DIR", "artifacts/ocr_fine_deskew").strip() or "artifacts/ocr_fine_deskew"),
        perspective_save_images=_bool_env("OCR_PERSPECTIVE_SAVE_IMAGES", False),
        perspective_output_dir=Path(os.getenv("OCR_PERSPECTIVE_OUTPUT_DIR", "artifacts/ocr_perspective").strip() or "artifacts/ocr_perspective"),
    )
    if settings.max_upload_bytes <= 0:
        raise ValueError("API_MAX_UPLOAD_BYTES must be positive.")
    if settings.max_pdf_pages <= 0:
        raise ValueError("API_MAX_PDF_PAGES must be positive.")
    if settings.request_timeout_seconds <= 0:
        raise ValueError("API_REQUEST_TIMEOUT_SECONDS must be positive.")
    if settings.max_concurrent_ocr_requests <= 0:
        raise ValueError("API_MAX_CONCURRENT_OCR_REQUESTS must be positive.")
    if settings.max_filename_chars <= 0:
        raise ValueError("API_MAX_FILENAME_CHARS must be positive.")
    if settings.max_multipart_field_chars <= 0:
        raise ValueError("API_MAX_MULTIPART_FIELD_CHARS must be positive.")
    if settings.max_image_pixels <= 0:
        raise ValueError("API_MAX_IMAGE_PIXELS must be positive.")
    if settings.pdf_render_dpi <= 0:
        raise ValueError("API_PDF_RENDER_DPI must be positive.")
    if settings.pdf_max_rendered_width <= 0 or settings.pdf_max_rendered_height <= 0:
        raise ValueError("API_PDF_MAX_RENDERED_WIDTH and API_PDF_MAX_RENDERED_HEIGHT must be positive.")
    if settings.pdf_max_rendered_pixels <= 0 or settings.pdf_max_total_rendered_pixels <= 0:
        raise ValueError("API_PDF_MAX_RENDERED_PIXELS and API_PDF_MAX_TOTAL_RENDERED_PIXELS must be positive.")
    _validate_cors_origins(settings.cors_origins)
    return settings
