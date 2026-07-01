from pathlib import Path

import pymupdf

from config.settings import AppSettings
from core.models import OCRToken
from ocr.paddle_engine import run_paddle_ocr
from preprocessing import preprocess_document
from utils.geometry import box_center


def extract_tokens_from_pdf_page(
    page,
    page_index: int,
    y_offset: int = 0,
) -> list[OCRToken]:
    """
    Extract tokens from one digital PDF page.
    Does not use OCR.
    """

    tokens: list[OCRToken] = []

    words = page.get_text("words")

    for word in words:
        x1, y1, x2, y2, text, block_no, line_no, word_no = word

        text = str(text).strip()

        if not text:
            continue

        box = [
            int(x1),
            int(y1 + y_offset),
            int(x2),
            int(y2 + y_offset),
        ]

        cx, cy = box_center(box)

        tokens.append(
            OCRToken(
                text=text,
                bbox=box,
                confidence=1.0,
                cx=cx,
                cy=cy,
            )
        )

    return tokens


def is_digital_pdf_page(
    page,
    min_words: int = 10,
) -> bool:
    """
    Check if one PDF page contains real selectable text.

    If it has enough words, we treat it as digital.
    If not, we treat it as scanned/image page.
    """

    words = page.get_text("words")
    return len(words) >= min_words


def render_pdf_page_to_image(
    page,
    output_dir: str | Path,
    page_number: int,
    dpi: int = 300,
) -> Path:
    """
    Render one PDF page to a PNG image.
    """

    output_dir = Path(output_dir)
    output_dir.mkdir(parents=True, exist_ok=True)

    zoom = dpi / 72
    matrix = pymupdf.Matrix(zoom, zoom)

    pix = page.get_pixmap(
        matrix=matrix,
        alpha=False,
    )

    image_path = output_dir / f"page_{page_number}.png"
    pix.save(str(image_path))

    return image_path


def load_pdf_pages_as_tokens(
    pdf_path: str,
    settings: AppSettings,
    ocr=None,
    min_words_per_page: int = 10,
    dpi: int = 300,
) -> list[OCRToken]:
    """
    Load a PDF page by page.

    For each page:
    - If it is digital: extract text directly.
    - If it is scanned/image: render to image, preprocess, then OCR.

    Returns all tokens from all pages.
    """

    all_tokens: list[OCRToken] = []

    output_dir = Path(settings.output_dir)
    pdf_pages_dir = output_dir / "pdf_pages"
    pdf_preprocessing_dir = output_dir / "pdf_preprocessing_steps"

    y_offset = 0
    page_gap = 1000

    with pymupdf.open(pdf_path) as doc:
        for page_index, page in enumerate(doc):
            page_number = page_index + 1

            print(f"\nProcessing PDF page {page_number}/{len(doc)}...")

            page_rect = page.rect
            page_height = int(page_rect.height)

            if is_digital_pdf_page(page, min_words=min_words_per_page):
                print(f"Page {page_number} is digital. Extracting text directly...")

                page_tokens = extract_tokens_from_pdf_page(
                    page=page,
                    page_index=page_index,
                    y_offset=y_offset,
                )

                print(f"Digital tokens found on page {page_number}: {len(page_tokens)}")

            else:
                print(f"Page {page_number} is scanned/image. Rendering page to image...")

                image_path = render_pdf_page_to_image(
                    page=page,
                    output_dir=pdf_pages_dir,
                    page_number=page_number,
                    dpi=dpi,
                )

                ocr_image_path = image_path

                if settings.use_preprocessing:
                    print(f"Running preprocessing for PDF page {page_number}...")

                    page_preprocessing_dir = pdf_preprocessing_dir / f"page_{page_number}"

                    ocr_image_path = preprocess_document(
                        image_path=str(image_path),
                        output_dir=page_preprocessing_dir,
                        return_step=settings.preprocessing_step,
                    )

                    print(f"OCR image for page {page_number}: {ocr_image_path}")

                print(f"Running OCR on PDF page {page_number}...")

                page_tokens = run_paddle_ocr(
                    image_path=str(ocr_image_path),
                    settings=settings,
                    ocr=ocr,
                )

                print(f"OCR tokens found on page {page_number}: {len(page_tokens)}")

                # Offset OCR tokens so rows from different pages do not overlap vertically.
                page_tokens = offset_tokens_y(
                    tokens=page_tokens,
                    y_offset=y_offset,
                )

            all_tokens.extend(page_tokens)

            # Keep next page vertically separated.
            y_offset += page_height + page_gap

    return all_tokens


def offset_tokens_y(
    tokens: list[OCRToken],
    y_offset: int,
) -> list[OCRToken]:
    """
    Add y offset to tokens from scanned PDF pages.

    This prevents tokens from different pages from mixing together
    when line reconstruction groups tokens by y position.
    """

    if y_offset == 0:
        return tokens

    shifted_tokens: list[OCRToken] = []

    for token in tokens:
        box = [
            token.bbox[0],
            token.bbox[1] + y_offset,
            token.bbox[2],
            token.bbox[3] + y_offset,
        ]

        cx, cy = box_center(box)

        shifted_tokens.append(
            OCRToken(
                text=token.text,
                bbox=box,
                confidence=token.confidence,
                cx=cx,
                cy=cy,
            )
        )

    return shifted_tokens