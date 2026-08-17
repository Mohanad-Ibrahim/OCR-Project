from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from time import perf_counter
from typing import Any

import pymupdf

from config.settings import AppSettings
from core.models import OCRToken
from io_utils.image_io import read_image
from ocr.paddle_engine import run_paddle_ocr
from preprocessing import preprocess_document
from utils.geometry import box_center


PDF_ERROR_CODES = {
    "pdf_not_found",
    "pdf_empty",
    "invalid_pdf",
    "pdf_parse_failed",
    "pdf_encrypted",
    "pdf_password_required",
    "pdf_page_limit_exceeded",
    "pdf_render_failed",
    "pdf_resource_limit_exceeded",
}


@dataclass
class PdfLimits:
    max_pdf_size_bytes: int = 50 * 1024 * 1024
    max_page_count: int = 25
    render_dpi: int = 200
    max_rendered_width: int = 2200
    max_rendered_height: int = 3000
    max_rendered_pixels: int = 4_500_000
    max_total_rendered_pixels: int = 30_000_000


class PdfProcessingError(RuntimeError):
    def __init__(self, code: str, message: str, details: dict[str, Any] | None = None):
        super().__init__(message)
        self.code = code
        self.details = details or {}

    def to_dict(self) -> dict[str, Any]:
        return {"code": self.code, "message": str(self), "details": self.details}


def pdf_limits_from_settings(settings: AppSettings | None = None) -> PdfLimits:
    settings = settings or AppSettings()
    return PdfLimits(
        max_pdf_size_bytes=int(getattr(settings, "pdf_max_size_bytes", PdfLimits.max_pdf_size_bytes)),
        max_page_count=int(getattr(settings, "pdf_max_page_count", PdfLimits.max_page_count)),
        render_dpi=int(getattr(settings, "pdf_render_dpi", PdfLimits.render_dpi)),
        max_rendered_width=int(getattr(settings, "pdf_max_rendered_width", PdfLimits.max_rendered_width)),
        max_rendered_height=int(getattr(settings, "pdf_max_rendered_height", PdfLimits.max_rendered_height)),
        max_rendered_pixels=int(getattr(settings, "pdf_max_rendered_pixels", PdfLimits.max_rendered_pixels)),
        max_total_rendered_pixels=int(getattr(settings, "pdf_max_total_rendered_pixels", PdfLimits.max_total_rendered_pixels)),
    )


def portable_path(path: str | Path) -> str:
    return Path(path).name


def validate_pdf_input(pdf_path: str | Path, settings: AppSettings | None = None) -> dict[str, Any]:
    path = Path(pdf_path)
    limits = pdf_limits_from_settings(settings)
    if not path.exists():
        raise PdfProcessingError("pdf_not_found", "PDF file was not found.", {"file_name": portable_path(path)})
    size = path.stat().st_size
    if size == 0:
        raise PdfProcessingError("pdf_empty", "PDF file is empty.", {"file_name": portable_path(path)})
    if size > limits.max_pdf_size_bytes:
        raise PdfProcessingError(
            "pdf_resource_limit_exceeded",
            "PDF file exceeds configured size limit.",
            {"file_name": portable_path(path), "size_bytes": size, "max_size_bytes": limits.max_pdf_size_bytes},
        )
    with path.open("rb") as handle:
        signature = handle.read(5)
    if signature != b"%PDF-":
        raise PdfProcessingError("invalid_pdf", "File does not have a valid PDF signature.", {"file_name": portable_path(path)})
    try:
        doc = pymupdf.open(str(path))
    except Exception as exc:
        raise PdfProcessingError("pdf_parse_failed", "PDF parser failed to open the file.", {"file_name": portable_path(path), "error": type(exc).__name__}) from exc
    try:
        if doc.needs_pass:
            raise PdfProcessingError("pdf_password_required", "PDF requires a password.", {"file_name": portable_path(path)})
        if getattr(doc, "is_encrypted", False):
            raise PdfProcessingError("pdf_encrypted", "Encrypted PDF is not supported.", {"file_name": portable_path(path)})
        page_count = int(doc.page_count)
        if page_count <= 0:
            raise PdfProcessingError("pdf_parse_failed", "PDF has no pages.", {"file_name": portable_path(path), "page_count": page_count})
        if page_count > limits.max_page_count:
            raise PdfProcessingError(
                "pdf_page_limit_exceeded",
                "PDF page count exceeds configured limit.",
                {"file_name": portable_path(path), "page_count": page_count, "max_page_count": limits.max_page_count},
            )
        return {
            "file_name": portable_path(path),
            "size_bytes": size,
            "page_count": page_count,
            "encrypted": False,
            "limits": limits.__dict__,
        }
    finally:
        doc.close()


def printable_ratio(text: str) -> float:
    if not text:
        return 0.0
    printable = sum(1 for char in text if (char.isprintable() or char.isspace()) and char != "\ufffd")
    return round(printable / max(len(text), 1), 4)


def page_image_coverage(page) -> float:
    page_area = max(float(page.rect.width * page.rect.height), 1.0)
    coverage = 0.0
    try:
        blocks = page.get_text("dict").get("blocks", [])
    except Exception:
        return 0.0
    for block in blocks:
        if block.get("type") != 1:
            continue
        x1, y1, x2, y2 = block.get("bbox", (0, 0, 0, 0))
        coverage += max(0.0, float(x2 - x1)) * max(0.0, float(y2 - y1))
    return round(min(1.0, coverage / page_area), 4)


def classify_pdf_page(page, page_number: int) -> dict[str, Any]:
    try:
        words = page.get_text("words")
        text = page.get_text("text") or ""
    except Exception as exc:
        return {
            "page_number": page_number,
            "classification": "failed",
            "classification_confidence": 0.0,
            "evidence": {"error": type(exc).__name__},
        }
    text_blocks = set((int(word[5]), int(word[6])) for word in words) if words else set()
    char_count = len("".join(str(word[4]) for word in words))
    word_count = len(words)
    image_coverage = page_image_coverage(page)
    ratio = printable_ratio(text)
    meaningful_text = char_count >= 24 and word_count >= 6 and len(text_blocks) >= 2 and ratio >= 0.85
    meaningful_image = image_coverage >= 0.18
    if meaningful_text and meaningful_image:
        classification = "mixed_content"
        confidence = 0.88
    elif meaningful_text:
        classification = "native_text"
        confidence = 0.94
    elif meaningful_image:
        classification = "scanned_image"
        confidence = 0.86
    elif char_count == 0 and image_coverage < 0.02:
        classification = "empty"
        confidence = 0.9
    else:
        classification = "empty"
        confidence = 0.6
    return {
        "page_number": page_number,
        "classification": classification,
        "classification_confidence": confidence,
        "evidence": {
            "character_count": char_count,
            "word_count": word_count,
            "text_block_count": len(text_blocks),
            "image_coverage_ratio": image_coverage,
            "printable_character_ratio": ratio,
            "page_width": round(float(page.rect.width), 2),
            "page_height": round(float(page.rect.height), 2),
        },
    }


def attach_token_metadata(token: OCRToken, **metadata: Any) -> OCRToken:
    for key, value in metadata.items():
        setattr(token, key, value)
    return token


def extract_tokens_from_pdf_page(
    page,
    page_index: int,
    y_offset: int = 0,
    *,
    page_classification: str | None = None,
) -> list[OCRToken]:
    tokens: list[OCRToken] = []
    page_number = page_index + 1
    words = page.get_text("words")
    for word in words:
        x1, y1, x2, y2, text, block_no, line_no, word_no = word
        text = str(text).strip()
        if not text:
            continue
        box = [int(x1), int(y1 + y_offset), int(x2), int(y2 + y_offset)]
        cx, cy = box_center(box)
        token = OCRToken(text=text, bbox=box, confidence=None, cx=cx, cy=cy)
        attach_token_metadata(
            token,
            page_number=page_number,
            source_type="pdf_native_text",
            source_reliability="native",
            source_page_width=round(float(page.rect.width), 2),
            source_page_height=round(float(page.rect.height), 2),
            page_classification=page_classification or "native_text",
            pdf_block_no=int(block_no),
            pdf_line_no=int(line_no),
            pdf_word_no=int(word_no),
        )
        tokens.append(token)
    return tokens


def is_digital_pdf_page(page, min_words: int = 10) -> bool:
    return classify_pdf_page(page, 1)["classification"] == "native_text" and len(page.get_text("words")) >= min_words


def render_pdf_page_to_image(
    page,
    output_dir: str | Path,
    page_number: int,
    dpi: int = 200,
    limits: PdfLimits | None = None,
) -> Path:
    limits = limits or PdfLimits(render_dpi=dpi)
    output_dir = Path(output_dir)
    output_dir.mkdir(parents=True, exist_ok=True)
    zoom = dpi / 72
    width = int(page.rect.width * zoom)
    height = int(page.rect.height * zoom)
    if width > limits.max_rendered_width or height > limits.max_rendered_height or width * height > limits.max_rendered_pixels:
        scale = min(
            limits.max_rendered_width / max(width, 1),
            limits.max_rendered_height / max(height, 1),
            (limits.max_rendered_pixels / max(width * height, 1)) ** 0.5,
        )
        zoom *= max(0.1, scale)
    matrix = pymupdf.Matrix(zoom, zoom)
    try:
        pix = page.get_pixmap(matrix=matrix, alpha=False, colorspace=pymupdf.csRGB)
    except Exception as exc:
        raise PdfProcessingError("pdf_render_failed", "Failed to render PDF page.", {"page_number": page_number, "error": type(exc).__name__}) from exc
    if pix.width * pix.height > limits.max_rendered_pixels:
        raise PdfProcessingError(
            "pdf_resource_limit_exceeded",
            "Rendered page exceeds configured pixel limit.",
            {"page_number": page_number, "width": pix.width, "height": pix.height, "max_pixels": limits.max_rendered_pixels},
        )
    image_path = output_dir / f"page_{page_number:04d}.png"
    pix.save(str(image_path))
    return image_path


def offset_tokens_y(tokens: list[OCRToken], y_offset: int) -> list[OCRToken]:
    if y_offset == 0:
        return tokens
    shifted_tokens: list[OCRToken] = []
    for token in tokens:
        box = [token.bbox[0], token.bbox[1] + y_offset, token.bbox[2], token.bbox[3] + y_offset]
        cx, cy = box_center(box)
        shifted = OCRToken(text=token.text, bbox=box, confidence=token.confidence, cx=cx, cy=cy)
        for key, value in getattr(token, "__dict__", {}).items():
            if key not in {"text", "bbox", "confidence", "cx", "cy"}:
                setattr(shifted, key, value)
        shifted_tokens.append(shifted)
    return shifted_tokens


def render_and_ocr_page(
    *,
    page,
    page_number: int,
    settings: AppSettings,
    ocr: Any,
    output_dir: Path,
    page_classification: str,
    limits: PdfLimits,
) -> tuple[list[OCRToken], dict[str, Any], Any]:
    page_dir = output_dir / f"page_{page_number:04d}"
    image_path = render_pdf_page_to_image(page, page_dir, page_number, dpi=limits.render_dpi, limits=limits)
    ocr_image_path = image_path
    preprocessing_dir = None
    if settings.use_preprocessing:
        preprocessing_dir = page_dir / "working_images"
        ocr_image_path = preprocess_document(
            image_path=str(image_path),
            output_dir=preprocessing_dir,
            return_step=settings.preprocessing_step,
            save_debug_images=getattr(settings, "save_debug_images", False),
        )
    ocr_image = None
    try:
        tokens = run_paddle_ocr(str(ocr_image_path), settings, ocr=ocr)
        # Read the exact raster the OCR ran against -- the same coordinate
        # space its token bboxes are already in -- so debug drawing never
        # needs to re-derive or guess which file backed a given page's
        # tokens. Read before cleanup below may delete the file on disk.
        ocr_image = read_image(str(ocr_image_path))
    finally:
        if not getattr(settings, "save_debug_images", False):
            for path in {Path(image_path), Path(ocr_image_path)}:
                try:
                    path.unlink(missing_ok=True)
                except OSError:
                    pass
            for directory in [preprocessing_dir, page_dir]:
                if directory is None:
                    continue
                try:
                    Path(directory).rmdir()
                except OSError:
                    pass
    page_width = round(float(page.rect.width), 2)
    page_height = round(float(page.rect.height), 2)
    for token in tokens:
        attach_token_metadata(
            token,
            page_number=page_number,
            source_type="ocr_rasterized_pdf",
            source_reliability="ocr",
            source_page_width=page_width,
            source_page_height=page_height,
            page_classification=page_classification,
        )
    save_debug = getattr(settings, "save_debug_images", False)
    diagnostics = {
        "rendered_image": image_path.name if save_debug else None,
        "ocr_image": Path(ocr_image_path).name if save_debug else None,
        "ocr_image_path": str(ocr_image_path),
        "render_dpi": limits.render_dpi,
        "preprocessing_dir": preprocessing_dir.name if preprocessing_dir and save_debug else None,
    }
    return tokens, diagnostics, ocr_image


def load_pdf_pages_as_tokens(
    pdf_path: str,
    settings: AppSettings,
    ocr=None,
    min_words_per_page: int = 10,
    dpi: int = 200,
) -> list[OCRToken]:
    """Backward-compatible token loader. OCR-008 orchestration uses page-local APIs."""
    limits = pdf_limits_from_settings(settings)
    limits.render_dpi = dpi
    validate_pdf_input(pdf_path, settings)
    all_tokens: list[OCRToken] = []
    y_offset = 0
    page_gap = 1000
    output_dir = Path(settings.output_dir)
    with pymupdf.open(pdf_path) as doc:
        for page_index, page in enumerate(doc):
            page_number = page_index + 1
            page_class = classify_pdf_page(page, page_number)
            if page_class["classification"] in {"native_text", "mixed_content"} and is_digital_pdf_page(page, min_words=min_words_per_page):
                page_tokens = extract_tokens_from_pdf_page(page, page_index, y_offset=y_offset, page_classification=page_class["classification"])
            elif page_class["classification"] == "empty":
                page_tokens = []
            else:
                page_tokens, _, _ = render_and_ocr_page(
                    page=page,
                    page_number=page_number,
                    settings=settings,
                    ocr=ocr,
                    output_dir=output_dir / "pdf_pages",
                    page_classification=page_class["classification"],
                    limits=limits,
                )
                page_tokens = offset_tokens_y(page_tokens, y_offset)
            all_tokens.extend(page_tokens)
            y_offset += int(page.rect.height) + page_gap
    return all_tokens


def open_validated_pdf(pdf_path: str | Path, settings: AppSettings | None = None):
    validate_pdf_input(pdf_path, settings)
    return pymupdf.open(str(pdf_path))


def document_classification(page_classes: list[str]) -> str:
    meaningful = [item for item in page_classes if item not in {"empty", "failed"}]
    if not meaningful:
        return "unknown"
    if any(item == "mixed_content" for item in meaningful):
        return "mixed"
    unique = set(meaningful)
    if unique == {"native_text"}:
        return "native_text"
    if unique == {"scanned_image"}:
        return "scanned"
    return "mixed"


def processing_timer() -> float:
    return perf_counter()
