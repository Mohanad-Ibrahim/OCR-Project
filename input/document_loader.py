from config.settings import AppSettings
from core.models import OCRToken
from input.file_detector import detect_file_type
from input.pdf_loader import load_pdf_pages_as_tokens
from ocr.paddle_engine import run_paddle_ocr


def load_document_as_tokens(
    file_path: str,
    settings: AppSettings,
    ocr=None,
) -> list[OCRToken]:
    """
    Takes an image or PDF and returns OCRToken list.

    Image:
    - OCR directly on image path.

    PDF:
    - Process page by page.
    - Digital page: extract text directly.
    - Scanned page: render to image, preprocess, then OCR.
    """

    file_type = detect_file_type(file_path)

    if file_type == "image":
        return run_paddle_ocr(file_path, settings, ocr=ocr)

    if file_type == "pdf":
        return load_pdf_pages_as_tokens(
            pdf_path=file_path,
            settings=settings,
            ocr=ocr,
        )

    raise ValueError(f"Unsupported file type: {file_type}")