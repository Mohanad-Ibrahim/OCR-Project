"""Format-parity tests: JPG, PNG, single-page PDF, and multi-page PDF inputs
carrying the *same* synthetic report content must all funnel through the same
shared row-extraction/footer-exclusion machinery (layout/row_builder.py via
pipeline.process_tokens_to_rows) regardless of the original upload's file
extension, and debug-artifact generation must key off the selected OCR
raster input rather than the extension too.
"""

import asyncio
import io

import cv2
import numpy as np
import pymupdf
import pytest
from fastapi import UploadFile

from api.config import APISettings
from api.services import ocr_service
from config.settings import AppSettings
from pipeline import run_pipeline


LFT_ROWS = [
    ("ALT", "28", "U/L", "7-56"),
    ("AST", "24", "U/L", "5-40"),
    ("ALP", "95", "U/L", "44-147"),
    ("BILIRUBIN", "0.8", "mg/dL", "0.1-1.2"),
    ("DBILIRUBIN", "0.2", "mg/dL", "0.0-0.3"),
    ("PROTEIN", "7.1", "g/dL", "6.0-8.3"),
    ("ALBUMIN", "4.2", "g/dL", "3.5-5.0"),
    ("GLOBULIN", "2.9", "g/dL", "2.0-3.5"),
    ("AGRATIO", "1.4", "ratio", "1.0-2.5"),
    ("GGT", "32", "U/L", "8-61"),
]
FOOTER_TEXT = "Synthetic data — not for diagnosis or treatment."
HEADER_MAP = {"test_name": "Test", "result_value": "Result", "unit": "Unit", "reference_range": "Range"}
CELL_ORDER = ("test_name", "result_value", "unit", "reference_range")


class FakeOcr:
    """Stands in for a loaded PaddleOCR model: returns the same fixed report
    content regardless of which raster file it is pointed at, so JPG, PNG,
    and an OCR-rasterized PDF page all yield identical tokens.
    """

    def __init__(self, rec_texts, rec_boxes):
        self.rec_texts = rec_texts
        self.rec_boxes = rec_boxes

    def predict(self, image_path):
        return [
            {
                "res": {
                    "overall_ocr_res": {
                        "rec_texts": self.rec_texts,
                        "rec_scores": [0.95] * len(self.rec_texts),
                        "rec_boxes": self.rec_boxes,
                    }
                }
            }
        ]


def build_report_ocr_payload() -> tuple[list[str], list[list[int]]]:
    columns_x = {"test_name": 40, "result_value": 250, "unit": 380, "reference_range": 520}
    rec_texts: list[str] = []
    rec_boxes: list[list[int]] = []

    def add(key: str, text: str, y: int, height: int = 24) -> None:
        x = columns_x[key]
        width = max(30, len(text) * 9)
        rec_texts.append(text)
        rec_boxes.append([x, y, x + width, y + height])

    header_y = 20
    for key in CELL_ORDER:
        add(key, HEADER_MAP[key], header_y)

    row_y = 70
    for name, result, unit, ref in LFT_ROWS:
        add("test_name", name, row_y)
        add("result_value", result, row_y)
        add("unit", unit, row_y)
        add("reference_range", ref, row_y)
        row_y += 40

    footer_y = row_y + 150
    rec_texts.append(FOOTER_TEXT)
    rec_boxes.append([40, footer_y, 40 + len(FOOTER_TEXT) * 8, footer_y + 24])
    return rec_texts, rec_boxes


def make_report_raster(path, size=(700, 700)) -> None:
    # Pixel content is irrelevant -- FakeOcr ignores it -- only a real
    # decodable image file is required so read_image()/preprocessing succeed.
    image = np.full((size[1], size[0], 3), 255, dtype=np.uint8)
    cv2.imwrite(str(path), image)


def make_native_report_pdf(path) -> None:
    doc = pymupdf.open()
    page = doc.new_page(width=612, height=792)
    positions = {"test_name": 40, "result_value": 200, "unit": 320, "reference_range": 420}
    y = 50
    for key in CELL_ORDER:
        page.insert_text((positions[key], y), HEADER_MAP[key], fontsize=11)
    y += 30
    for name, result, unit, ref in LFT_ROWS:
        page.insert_text((positions["test_name"], y), name, fontsize=10.5)
        page.insert_text((positions["result_value"], y), result, fontsize=10.5)
        page.insert_text((positions["unit"], y), unit, fontsize=10.5)
        page.insert_text((positions["reference_range"], y), ref, fontsize=10.5)
        y += 26
    y += 90
    page.insert_text((positions["test_name"], y), FOOTER_TEXT, fontsize=9)
    doc.save(str(path))
    doc.close()


def make_multi_page_report_pdf(path, dummy_image_path) -> None:
    image = np.full((50, 50, 3), 255, dtype=np.uint8)
    cv2.imwrite(str(dummy_image_path), image)
    doc = pymupdf.open()
    doc.new_page(width=612, height=792)  # blank cover page -> classified "empty"
    page2 = doc.new_page(width=612, height=792)
    page2.insert_image(page2.rect, filename=str(dummy_image_path))
    doc.save(str(path))
    doc.close()


def base_settings(path, output_dir, **overrides) -> AppSettings:
    values = {
        "image_path": str(path),
        "output_dir": str(output_dir),
        "use_preprocessing": False,
        "preprocessing_step": "enhanced",
        "min_match_score": 0.78,
        "y_tolerance": 18,
        "pdf_max_page_count": 10,
    }
    values.update(overrides)
    return AppSettings(**values)


@pytest.fixture
def report_ocr_payload():
    return build_report_ocr_payload()


@pytest.fixture
def report_inputs(tmp_path, report_ocr_payload):
    rec_texts, rec_boxes = report_ocr_payload
    jpg_path = tmp_path / "report.jpg"
    png_path = tmp_path / "report.png"
    pdf_single_path = tmp_path / "report_single.pdf"
    pdf_multi_path = tmp_path / "report_multi.pdf"

    make_report_raster(jpg_path)
    make_report_raster(png_path)
    make_native_report_pdf(pdf_single_path)
    make_multi_page_report_pdf(pdf_multi_path, tmp_path / "multi_dummy.png")

    return {
        "jpg": jpg_path,
        "png": png_path,
        "pdf_single": pdf_single_path,
        "pdf_multi": pdf_multi_path,
        "rec_texts": rec_texts,
        "rec_boxes": rec_boxes,
    }


def run_all_formats(report_inputs, tmp_path, **settings_overrides):
    rec_texts, rec_boxes = report_inputs["rec_texts"], report_inputs["rec_boxes"]
    fake_ocr = FakeOcr(rec_texts, rec_boxes)

    results = {}
    for key in ("jpg", "png", "pdf_single", "pdf_multi"):
        settings = base_settings(report_inputs[key], tmp_path / f"out_{key}", **settings_overrides)
        needs_ocr = key != "pdf_single"
        result = run_pipeline(settings, ocr=fake_ocr if needs_ocr else None)
        results[key] = (settings, result)
    return results


class TestRowAndFooterParity:
    def test_identical_rows_extracted_across_all_four_formats(self, report_inputs, tmp_path):
        results = run_all_formats(report_inputs, tmp_path)

        jpg_rows = results["jpg"][1]["rows"]
        png_rows = results["png"][1]["rows"]
        pdf_single_rows = results["pdf_single"][1]["rows"]
        pdf_multi_rows = results["pdf_multi"][1]["rows"]

        assert len(jpg_rows) == 10
        assert len(png_rows) == 10
        assert len(pdf_single_rows) == 10
        assert len(pdf_multi_rows) == 10

        def signature(rows):
            return [
                {k: v for k, v in row["cells"].items()}
                for row in sorted(rows, key=lambda r: r["cells"].get("test_name") or "")
            ]

        assert signature(jpg_rows) == signature(png_rows)
        assert signature(jpg_rows) == signature(pdf_single_rows)
        assert signature(jpg_rows) == signature(pdf_multi_rows)

    def test_footer_text_excluded_from_extracted_rows_in_all_four_formats(self, report_inputs, tmp_path):
        results = run_all_formats(report_inputs, tmp_path)

        for key, (_settings, result) in results.items():
            encoded = " ".join(
                str(value)
                for row in result["rows"]
                for value in row["cells"].values()
                if value
            )
            assert "Synthetic data" not in encoded, f"footer leaked into rows for {key}"
            assert "diagnosis" not in encoded, f"footer leaked into rows for {key}"


class TestDebugArtifactParity:
    def test_debug_artifacts_generated_for_all_formats_when_enabled(self, report_inputs, tmp_path):
        results = run_all_formats(report_inputs, tmp_path, save_debug_images=True)
        names = ("annotated_columns.png", "annotated_rows.png", "annotated_columns_and_rows.png")

        # Native-text PDF pages have no OCR raster to draw on -- no annotated
        # images are possible for pdf_single, matching requirement 5 (the
        # decision keys off the selected raster OCR input, not the upload's
        # extension: an image-format upload and an image-backed PDF page both
        # get artifacts, a vector-text PDF page never can).
        for key in ("jpg", "png"):
            out_dir = tmp_path / f"out_{key}"
            for name in names:
                assert (out_dir / name).exists(), f"missing {name} for {key}"

        # pdf_multi's real content lives on the rasterized page (page 2); its
        # own page directory must hold the artifacts, never the document root.
        multi_page_dir = tmp_path / "out_pdf_multi" / "pdf_pages" / "page_0002"
        for name in names:
            assert (multi_page_dir / name).exists(), f"missing {name} for pdf_multi page 2"

    def test_no_debug_artifacts_generated_when_disabled(self, report_inputs, tmp_path):
        results = run_all_formats(report_inputs, tmp_path, save_debug_images=False)
        names = ("annotated_columns.png", "annotated_rows.png", "annotated_columns_and_rows.png")

        for key in ("jpg", "png", "pdf_single"):
            out_dir = tmp_path / f"out_{key}"
            for name in names:
                assert not (out_dir / name).exists(), f"unexpected {name} for {key}"

        multi_page_dir = tmp_path / "out_pdf_multi" / "pdf_pages" / "page_0002"
        assert not multi_page_dir.exists() or not any(multi_page_dir.glob("annotated_*.png"))


class TestPersistentArtifactsSurviveTempWorkspaceCleanup:
    async def _run_analyze_upload(self, monkeypatch, path, filename, content_type, tmp_path, request_id):
        rec_texts, rec_boxes = build_report_ocr_payload()
        fake_ocr = FakeOcr(rec_texts, rec_boxes)
        monkeypatch.setattr(ocr_service, "get_ocr_engine", lambda language, app_settings: fake_ocr)

        debug_root = tmp_path / "persisted_debug_images"
        settings = APISettings(
            save_debug_images=True,
            debug_images_output_dir=debug_root,
            temp_root=tmp_path / "workspace_root",
        )
        data = path.read_bytes()
        upload = UploadFile(filename=filename, file=io.BytesIO(data))
        result = await ocr_service.analyze_upload(
            file=upload,
            language="auto",
            preprocessing_step="enhanced",
            continue_on_page_error=True,
            include_diagnostics=False,
            request_id=request_id,
            settings=settings,
        )
        return result, debug_root

    def test_image_debug_artifacts_persist_after_request(self, report_inputs, tmp_path, monkeypatch):
        result, debug_root = asyncio.run(
            self._run_analyze_upload(
                monkeypatch, report_inputs["jpg"], "report.jpg", "image/jpeg", tmp_path, "parity-jpg"
            )
        )

        assert len(result["rows"]) == 10
        persisted_dir = debug_root / "parity-jpg"
        names = ("annotated_columns.png", "annotated_rows.png", "annotated_columns_and_rows.png")
        for name in names:
            file_path = persisted_dir / name
            assert file_path.exists(), f"{file_path} missing after request completed"
            assert file_path.stat().st_size > 0

    def test_multi_page_pdf_debug_artifacts_persist_per_page_after_request(self, report_inputs, tmp_path, monkeypatch):
        result, debug_root = asyncio.run(
            self._run_analyze_upload(
                monkeypatch,
                report_inputs["pdf_multi"],
                "report_multi.pdf",
                "application/pdf",
                tmp_path,
                "parity-pdf-multi",
            )
        )

        assert len(result["rows"]) == 10
        persisted_dir = debug_root / "parity-pdf-multi-page_0002"
        names = ("annotated_columns.png", "annotated_rows.png", "annotated_columns_and_rows.png")
        for name in names:
            file_path = persisted_dir / name
            assert file_path.exists(), f"{file_path} missing after request completed"
            assert file_path.stat().st_size > 0
