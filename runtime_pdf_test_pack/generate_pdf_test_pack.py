from __future__ import annotations

import json
import shutil
from pathlib import Path
from typing import Any

import pymupdf
from PIL import Image, ImageDraw, ImageFont, features


PACK_DIR = Path(__file__).resolve().parent
GENERATED_INPUTS_DIR = PACK_DIR / "generated_inputs"

PDF_FILENAMES = [
    "native_english_single.pdf",
    "scanned_english_single.pdf",
    "native_arabic_single.pdf",
    "scanned_arabic_single.pdf",
    "mixed_multi_page.pdf",
    "partial_failure_or_edge_case.pdf",
]

ENGLISH_CBC_ROWS = [
    ("Hemoglobin", "13.4", "g/dL", "13.0-17.0"),
    ("Red Blood Cells", "4.8", "x10^6/uL", "4.2-5.9"),
    ("White Blood Cells", "7.2", "x10^3/uL", "4.0-11.0"),
    ("Platelets", "250", "x10^3/uL", "150-450"),
    ("Hematocrit", "42", "%", "40-50"),
    ("MCV", "88", "fL", "80-100"),
]

ARABIC_CBC_ROWS = [
    ("الهيموغلوبين", "13.4", "g/dL", "13.0-17.0"),
    ("عدد كريات الدم الحمراء", "4.8", "x10^6/uL", "4.2-5.9"),
    ("عدد كريات الدم البيضاء", "7.2", "x10^3/uL", "4.0-11.0"),
    ("عدد الصفائح الدموية", "250", "x10^3/uL", "150-450"),
    ("الهيماتوكريت", "42", "%", "40-50"),
]

ARABIC_DIABETES_ROWS = [
    ("سكر الدم الصائم", "105", "mg/dL", "70-99"),
    ("سكر الدم العشوائي", "140", "mg/dL", "70-140"),
    ("سكر الدم بعد الطعام", "155", "mg/dL", "<140"),
    ("السكر التراكمي", "6.1", "%", "4.0-5.6"),
    ("متوسط السكر التقديري", "128", "mg/dL", "68-114"),
    ("الإنسولين الصائم", "12", "uIU/mL", "2-25"),
    ("الببتيد سي", "2.1", "ng/mL", "0.8-3.1"),
]


def find_system_font(prefer_arabic: bool = False) -> Path | None:
    candidates = [
        Path(r"C:\Windows\Fonts\tahoma.ttf"),
        Path(r"C:\Windows\Fonts\arial.ttf"),
        Path(r"C:\Windows\Fonts\segoeui.ttf"),
        Path("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"),
        Path("/usr/share/fonts/truetype/noto/NotoNaskhArabic-Regular.ttf"),
        Path("/System/Library/Fonts/Supplemental/Arial Unicode.ttf"),
        Path("/Library/Fonts/Arial Unicode.ttf"),
    ]
    if not prefer_arabic:
        candidates = [Path(r"C:\Windows\Fonts\arial.ttf"), Path("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf")] + candidates
    for path in candidates:
        if path.exists():
            return path
    return None


def safe_recreate_generated_inputs(pack_dir: Path = PACK_DIR) -> Path:
    root = pack_dir.resolve()
    target = (root / "generated_inputs").resolve()
    if target.parent != root or target.name != "generated_inputs":
        raise RuntimeError(f"Refusing to recreate unsafe generated_inputs path: {target}")
    if target.exists():
        shutil.rmtree(target)
    target.mkdir(parents=True, exist_ok=True)
    return target


def draw_native_english_table(page: pymupdf.Page, title: str, rows: list[tuple[str, str, str, str]]) -> None:
    x = [42, 215, 315, 420]
    y = 52
    page.insert_text((42, 28), title, fontsize=14)
    headers = ["Test Name", "Result", "Unit", "Reference Range"]
    for idx, header in enumerate(headers):
        page.insert_text((x[idx], y), header, fontsize=11)
    page.draw_line((36, y + 8), (555, y + 8), color=(0, 0, 0), width=0.6)
    y += 28
    for test_name, result, unit, reference in rows:
        for idx, value in enumerate([test_name, result, unit, reference]):
            page.insert_text((x[idx], y), value, fontsize=10.5)
        y += 25


def draw_scanned_table_image(
    rows: list[tuple[str, str, str, str]],
    *,
    language: str,
    font_path: Path | None,
    width: int = 1500,
    height: int = 1050,
) -> Image.Image:
    image = Image.new("RGB", (width, height), "white")
    draw = ImageDraw.Draw(image)
    try:
        font = ImageFont.truetype(str(font_path), 42) if font_path else ImageFont.load_default()
        font_bold = ImageFont.truetype(str(font_path), 46) if font_path else ImageFont.load_default()
    except Exception:
        font = ImageFont.load_default()
        font_bold = ImageFont.load_default()

    draw.rectangle((55, 55, width - 55, height - 55), outline="black", width=4)
    if language == "ar":
        headers = ["Reference Range", "Unit", "Result", "Test Name"]
        columns = [80, 390, 620, 790]
        title = "Synthetic Arabic Lab Table"
        direction = "rtl" if features.check("raqm") else None
    else:
        headers = ["Test Name", "Result", "Unit", "Reference Range"]
        columns = [80, 610, 840, 1060]
        title = "Synthetic English Lab Table"
        direction = None

    draw.text((80, 85), title, fill="black", font=font_bold)
    y = 170
    for col_x, header in zip(columns, headers):
        draw.text((col_x, y), header, fill="black", font=font_bold)
    draw.line((70, y + 62, width - 70, y + 62), fill="black", width=3)
    y += 105

    for test_name, result, unit, reference in rows:
        values = [reference, unit, result, test_name] if language == "ar" else [test_name, result, unit, reference]
        for col_x, value in zip(columns, values):
            kwargs = {"direction": direction} if direction else {}
            draw.text((col_x, y), value, fill="black", font=font, **kwargs)
        y += 86
    return image


def image_to_pdf_page(doc: pymupdf.Document, image: Image.Image, image_path: Path) -> None:
    image.save(image_path)
    page = doc.new_page(width=595, height=842)
    page.insert_image(page.rect, filename=str(image_path))
    image_path.unlink(missing_ok=True)


def create_native_english_single(path: Path) -> None:
    doc = pymupdf.open()
    page = doc.new_page(width=595, height=842)
    draw_native_english_table(page, "Native English CBC", ENGLISH_CBC_ROWS)
    doc.save(str(path))
    doc.close()


def create_scanned_english_single(path: Path, font_path: Path | None) -> None:
    doc = pymupdf.open()
    image = draw_scanned_table_image(ENGLISH_CBC_ROWS, language="en", font_path=font_path)
    image_to_pdf_page(doc, image, path.with_suffix(".tmp.png"))
    doc.save(str(path))
    doc.close()


def create_native_arabic_single(path: Path, font_path: Path | None) -> str:
    doc = pymupdf.open()
    page = doc.new_page(width=595, height=842)
    draw_native_english_table(page, "Native fallback layer for Arabic PDF", ENGLISH_CBC_ROWS)
    image = draw_scanned_table_image(ARABIC_CBC_ROWS, language="ar", font_path=font_path, height=760)
    image_path = path.with_suffix(".arabic_visual.png")
    image.save(image_path)
    page.insert_image(pymupdf.Rect(40, 255, 555, 770), filename=str(image_path))
    image_path.unlink(missing_ok=True)
    doc.set_metadata({"title": "Synthetic native Arabic PDF fallback", "subject": "Arabic strings are logical Unicode in expected_manifest.json"})
    doc.save(str(path))
    doc.close()
    return "native_arabic_visual_fallback"


def create_scanned_arabic_single(path: Path, font_path: Path | None) -> None:
    doc = pymupdf.open()
    image = draw_scanned_table_image(ARABIC_DIABETES_ROWS, language="ar", font_path=font_path, height=1120)
    image_to_pdf_page(doc, image, path.with_suffix(".tmp.png"))
    doc.save(str(path))
    doc.close()


def create_mixed_multi_page(path: Path, font_path: Path | None) -> None:
    doc = pymupdf.open()
    page1 = doc.new_page(width=595, height=842)
    draw_native_english_table(page1, "Page 1 Native English CBC", ENGLISH_CBC_ROWS[:5])
    image = draw_scanned_table_image(ARABIC_DIABETES_ROWS, language="ar", font_path=font_path, height=1120)
    image_to_pdf_page(doc, image, path.with_suffix(".p2.png"))
    page3 = doc.new_page(width=595, height=842)
    page3.insert_text((42, 80), "Notes only.", fontsize=12)
    page4 = doc.new_page(width=595, height=842)
    draw_native_english_table(page4, "Page 4 Native English CBC", ENGLISH_CBC_ROWS[1:])
    doc.save(str(path))
    doc.close()


def create_partial_failure_or_edge_case(path: Path) -> None:
    doc = pymupdf.open()
    page1 = doc.new_page(width=595, height=842)
    draw_native_english_table(page1, "Usable Native Page", ENGLISH_CBC_ROWS[:5])
    doc.new_page(width=595, height=842)
    page3 = doc.new_page(width=595, height=842)
    page3.insert_text((42, 80), "Reviewer notes only. No lab table on this page.", fontsize=12)
    doc.save(str(path))
    doc.close()


def build_expected_manifest(native_arabic_mode: str) -> dict[str, Any]:
    return {
        "native_english_single.pdf": {
            "expected_document_classification": "native_text",
            "expected_page_count": 1,
            "expected_page_classifications": ["native_text"],
            "expected_page_statuses": [["success", "partial"]],
            "expected_min_rows": 5,
            "expected_language": "en",
            "expected_source_types": ["pdf_native_text"],
            "expected_canonical_test_names": ["Hemoglobin", "Red Blood Cells", "White Blood Cells / Leukocytes", "Platelets", "Hematocrit"],
            "expects_empty_or_non_table_page": False,
        },
        "scanned_english_single.pdf": {
            "expected_document_classification": "scanned",
            "expected_page_count": 1,
            "expected_page_classifications": ["scanned_image"],
            "expected_page_statuses": [["success", "partial"]],
            "expected_min_rows": 1,
            "expected_language": "en",
            "expected_source_types": ["ocr_rasterized_pdf"],
            "expected_canonical_test_names": [],
            "expects_empty_or_non_table_page": False,
            "requires_paddleocr": True,
        },
        "native_arabic_single.pdf": {
            "expected_document_classification": "mixed",
            "expected_page_count": 1,
            "expected_page_classifications": ["mixed_content"],
            "expected_page_statuses": [["success", "partial"]],
            "expected_min_rows": 5,
            "expected_language": "ar_visual_native_fallback",
            "expected_source_types": ["pdf_native_text"],
            "expected_arabic_rows_logical": [row[0] for row in ARABIC_CBC_ROWS],
            "expected_canonical_test_names": ["Hemoglobin", "Red Blood Cells", "White Blood Cells / Leukocytes", "Platelets", "Hematocrit"],
            "expects_empty_or_non_table_page": False,
            "native_arabic_mode": native_arabic_mode,
        },
        "scanned_arabic_single.pdf": {
            "expected_document_classification": "scanned",
            "expected_page_count": 1,
            "expected_page_classifications": ["scanned_image"],
            "expected_page_statuses": [["success", "partial"]],
            "expected_min_rows": 1,
            "expected_language": "ar",
            "expected_source_types": ["ocr_rasterized_pdf"],
            "expected_arabic_rows_logical": [row[0] for row in ARABIC_DIABETES_ROWS],
            "expected_canonical_test_names": [],
            "expects_empty_or_non_table_page": False,
            "requires_paddleocr": True,
        },
        "mixed_multi_page.pdf": {
            "expected_document_classification": "mixed",
            "expected_page_count": 4,
            "expected_page_classifications": ["native_text", "scanned_image", "empty", "native_text"],
            "expected_page_statuses": [["success", "partial"], ["success", "partial"], ["skipped_empty"], ["success", "partial"]],
            "expected_min_rows": 6,
            "expected_language": "mixed",
            "expected_source_types": ["pdf_native_text", "ocr_rasterized_pdf"],
            "expected_empty_pages": [3],
            "expects_empty_or_non_table_page": True,
            "requires_paddleocr": True,
        },
        "partial_failure_or_edge_case.pdf": {
            "expected_document_classification": "native_text",
            "expected_page_count": 3,
            "expected_page_classifications": ["native_text", "empty", "empty"],
            "expected_page_statuses": [["success", "partial"], ["skipped_empty"], ["skipped_empty"]],
            "expected_min_rows": 5,
            "expected_language": "en",
            "expected_source_types": ["pdf_native_text"],
            "expected_empty_pages": [2, 3],
            "expects_empty_or_non_table_page": True,
        },
    }


def generate_pack(pack_dir: Path = PACK_DIR) -> dict[str, Any]:
    generated_dir = safe_recreate_generated_inputs(pack_dir)
    font_path = find_system_font(prefer_arabic=True)
    latin_font_path = find_system_font(prefer_arabic=False)

    create_native_english_single(generated_dir / "native_english_single.pdf")
    create_scanned_english_single(generated_dir / "scanned_english_single.pdf", latin_font_path)
    native_arabic_mode = create_native_arabic_single(generated_dir / "native_arabic_single.pdf", font_path)
    create_scanned_arabic_single(generated_dir / "scanned_arabic_single.pdf", font_path)
    create_mixed_multi_page(generated_dir / "mixed_multi_page.pdf", font_path)
    create_partial_failure_or_edge_case(generated_dir / "partial_failure_or_edge_case.pdf")

    manifest = build_expected_manifest(native_arabic_mode)
    manifest_path = generated_dir / "expected_manifest.json"
    manifest_path.write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")

    summary = {
        "generated_dir": str(generated_dir),
        "pdfs": [
            {"file_name": name, "size_bytes": (generated_dir / name).stat().st_size}
            for name in PDF_FILENAMES
        ],
        "manifest": str(manifest_path),
        "arabic_rendering": {
            "pillow_raqm": bool(features.check("raqm")),
            "system_font_found": font_path is not None,
            "native_arabic_mode": native_arabic_mode,
        },
    }
    return summary


def main() -> int:
    summary = generate_pack()
    print(f"Generated inputs: {summary['generated_dir']}")
    for item in summary["pdfs"]:
        print(f"- {item['file_name']}: {item['size_bytes']} bytes")
    print(f"- expected_manifest.json: {Path(summary['manifest']).stat().st_size} bytes")
    print("Arabic rendering:")
    print(f"- Pillow RAQM available: {summary['arabic_rendering']['pillow_raqm']}")
    print(f"- System font found: {summary['arabic_rendering']['system_font_found']}")
    print(f"- Native Arabic mode: {summary['arabic_rendering']['native_arabic_mode']}")
    print(f"Summary: generated {len(summary['pdfs'])} PDFs and one expected manifest.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
