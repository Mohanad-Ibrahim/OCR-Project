import json
from pathlib import Path

import cv2
import numpy as np
import pymupdf
import pytest

from config.settings import AppSettings
from core.models import OCRToken, RawTableRow
from exporters.json_exporter import rows_to_json
from exporters.html_exporter import full_result_to_html_table
from input.pdf_loader import (
    PdfProcessingError,
    classify_pdf_page,
    document_classification,
    extract_tokens_from_pdf_page,
    render_pdf_page_to_image,
    validate_pdf_input,
)
from pipeline import run_pipeline


def make_native_pdf(path: Path, pages: list[list[str]]) -> Path:
    doc = pymupdf.open()
    for lines in pages:
        page = doc.new_page(width=420, height=300)
        y = 50
        for line in lines:
            page.insert_text((40, y), line, fontsize=12)
            y += 24
    doc.save(str(path))
    doc.close()
    return path


def make_native_table_pdf(path: Path, pages: list[list[tuple[str, str, str, str]]]) -> Path:
    doc = pymupdf.open()
    for rows in pages:
        page = doc.new_page(width=520, height=360)
        positions = {"test": 40, "result": 180, "unit": 290, "range": 390}
        page.insert_text((positions["test"], 50), "Test", fontsize=12)
        page.insert_text((positions["result"], 50), "Result", fontsize=12)
        page.insert_text((positions["unit"], 50), "Unit", fontsize=12)
        page.insert_text((positions["range"], 50), "Range", fontsize=12)
        y = 85
        for test_name, result, unit, reference in rows:
            page.insert_text((positions["test"], y), test_name, fontsize=12)
            page.insert_text((positions["result"], y), result, fontsize=12)
            page.insert_text((positions["unit"], y), unit, fontsize=12)
            page.insert_text((positions["range"], y), reference, fontsize=12)
            y += 28
    doc.save(str(path))
    doc.close()
    return path


def make_scanned_pdf(path: Path, image_path: Path) -> Path:
    image = np.full((260, 360, 3), 255, dtype=np.uint8)
    cv2.line(image, (40, 60), (320, 60), (0, 0, 0), 2)
    cv2.putText(image, "Test Result Unit Range", (40, 100), cv2.FONT_HERSHEY_SIMPLEX, 0.6, (0, 0, 0), 1)
    cv2.imwrite(str(image_path), image)
    doc = pymupdf.open()
    page = doc.new_page(width=420, height=300)
    page.insert_image(page.rect, filename=str(image_path))
    doc.save(str(path))
    doc.close()
    return path


def make_mixed_pdf(path: Path, image_path: Path) -> Path:
    make_scanned_pdf(path, image_path)
    doc = pymupdf.open(str(path))
    page = doc[0]
    page.insert_text((40, 40), "Test Result Unit Range", fontsize=12)
    page.insert_text((40, 70), "Hemoglobin 12 g/dL 10-15", fontsize=12)
    doc.saveIncr()
    doc.close()
    return path


class FakeOcr:
    def predict(self, image_path):
        return [
            {
                "res": {
                    "overall_ocr_res": {
                        "rec_texts": ["Test", "Result", "Unit", "Range", "Hemoglobin", "12", "g/dL", "10-15"],
                        "rec_scores": [0.99] * 8,
                        "rec_boxes": [
                            [20, 20, 60, 40],
                            [120, 20, 180, 40],
                            [220, 20, 260, 40],
                            [320, 20, 380, 40],
                            [20, 70, 90, 90],
                            [120, 70, 150, 90],
                            [220, 70, 260, 90],
                            [320, 70, 380, 90],
                        ],
                    }
                }
            }
        ]


def pdf_settings(path: Path, output_dir: Path, **overrides):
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


def test_valid_pdf_signature_accepted(tmp_path):
    pdf = make_native_pdf(tmp_path / "native.pdf", [["Test Result Unit Range", "Hemoglobin 12 g/dL 10-15"]])

    validation = validate_pdf_input(pdf)

    assert validation["page_count"] == 1
    assert validation["file_name"] == "native.pdf"


def test_fake_pdf_extension_rejected(tmp_path):
    fake = tmp_path / "fake.pdf"
    fake.write_text("not a pdf", encoding="utf-8")

    with pytest.raises(PdfProcessingError) as exc:
        validate_pdf_input(fake)

    assert exc.value.code == "invalid_pdf"


def test_empty_pdf_rejected(tmp_path):
    empty = tmp_path / "empty.pdf"
    empty.write_bytes(b"")

    with pytest.raises(PdfProcessingError) as exc:
        validate_pdf_input(empty)

    assert exc.value.code == "pdf_empty"


def test_malformed_pdf_handled_safely(tmp_path):
    malformed = tmp_path / "malformed.pdf"
    malformed.write_bytes(b"%PDF-\nnot valid")

    with pytest.raises(PdfProcessingError) as exc:
        validate_pdf_input(malformed)

    assert exc.value.code == "pdf_parse_failed"


def test_encrypted_pdf_gets_stable_error(tmp_path):
    pdf = tmp_path / "encrypted.pdf"
    doc = pymupdf.open()
    doc.new_page()
    doc.save(str(pdf), encryption=pymupdf.PDF_ENCRYPT_AES_256, owner_pw="owner", user_pw="user")
    doc.close()

    with pytest.raises(PdfProcessingError) as exc:
        validate_pdf_input(pdf)

    assert exc.value.code in {"pdf_password_required", "pdf_encrypted"}


def test_page_limit_and_file_size_limit_enforced(tmp_path):
    pdf = make_native_pdf(tmp_path / "two_pages.pdf", [["page one text"] * 3, ["page two text"] * 3])

    with pytest.raises(PdfProcessingError) as page_exc:
        validate_pdf_input(pdf, AppSettings(pdf_max_page_count=1))
    with pytest.raises(PdfProcessingError) as size_exc:
        validate_pdf_input(pdf, AppSettings(pdf_max_size_bytes=10))

    assert page_exc.value.code == "pdf_page_limit_exceeded"
    assert size_exc.value.code == "pdf_resource_limit_exceeded"


def test_zero_page_pdf_handled_with_stable_error(tmp_path, monkeypatch):
    pdf = tmp_path / "zero.pdf"
    pdf.write_bytes(b"%PDF-\n")

    class EmptyDoc:
        needs_pass = False
        is_encrypted = False
        page_count = 0

        def close(self):
            pass

    monkeypatch.setattr("input.pdf_loader.pymupdf.open", lambda _path: EmptyDoc())

    with pytest.raises(PdfProcessingError) as exc:
        validate_pdf_input(pdf)

    assert exc.value.code == "pdf_parse_failed"


def test_page_classification_native_scanned_mixed_empty_and_footer_only(tmp_path):
    native = make_native_pdf(tmp_path / "native.pdf", [["Test Result Unit Range", "Hemoglobin 12 g/dL 10-15", "Platelets 250 x1000/cumm 150-450"]])
    scanned = make_scanned_pdf(tmp_path / "scanned.pdf", tmp_path / "scan.png")
    mixed = make_mixed_pdf(tmp_path / "mixed.pdf", tmp_path / "mixed.png")
    empty = make_native_pdf(tmp_path / "empty_page.pdf", [[]])
    footer = make_native_pdf(tmp_path / "footer.pdf", [["1"]])

    with pymupdf.open(str(native)) as doc:
        assert classify_pdf_page(doc[0], 1)["classification"] == "native_text"
    with pymupdf.open(str(scanned)) as doc:
        assert classify_pdf_page(doc[0], 1)["classification"] == "scanned_image"
    with pymupdf.open(str(mixed)) as doc:
        assert classify_pdf_page(doc[0], 1)["classification"] == "mixed_content"
    with pymupdf.open(str(empty)) as doc:
        assert classify_pdf_page(doc[0], 1)["classification"] == "empty"
    with pymupdf.open(str(footer)) as doc:
        assert classify_pdf_page(doc[0], 1)["classification"] == "empty"


def test_classification_diagnostics_are_deterministic(tmp_path):
    native = make_native_pdf(tmp_path / "native.pdf", [["Test Result Unit Range", "Hemoglobin 12 g/dL 10-15", "Platelets 250 x1000/cumm 150-450"]])

    with pymupdf.open(str(native)) as doc:
        first = classify_pdf_page(doc[0], 1)
        second = classify_pdf_page(doc[0], 1)

    assert first == second
    assert set(first["evidence"]) == {
        "character_count",
        "word_count",
        "text_block_count",
        "image_coverage_ratio",
        "printable_character_ratio",
        "page_width",
        "page_height",
    }


def test_native_extraction_preserves_geometry_unicode_and_source(tmp_path):
    pdf = tmp_path / "arabic.pdf"
    doc = pymupdf.open()
    page = doc.new_page(width=420, height=300)
    page.insert_htmlbox(page.rect, "<div dir='rtl'>الفحص النتيجة الوحدة</div>")
    doc.save(str(pdf))
    doc.close()

    with pymupdf.open(str(pdf)) as doc:
        tokens = extract_tokens_from_pdf_page(doc[0], 0, page_classification="native_text")

    assert tokens
    assert all(token.confidence is None for token in tokens)
    assert all(getattr(token, "source_type") == "pdf_native_text" for token in tokens)
    assert all(getattr(token, "page_number") == 1 for token in tokens)
    assert any(any("\u0600" <= char <= "\uFEFF" for char in token.text) for token in tokens)


def test_scanned_page_renders_deterministically_with_limits(tmp_path):
    pdf = make_scanned_pdf(tmp_path / "scanned.pdf", tmp_path / "source.png")
    with pymupdf.open(str(pdf)) as doc:
        path = render_pdf_page_to_image(doc[0], tmp_path / "pages", 1, dpi=120)

    assert path.exists()
    image = cv2.imread(str(path))
    assert image.shape[0] > 0
    assert image.shape[1] > 0
    assert round(image.shape[1] / image.shape[0], 2) == round(420 / 300, 2)


def test_render_pixel_limit_is_enforced(tmp_path):
    pdf = make_scanned_pdf(tmp_path / "scanned.pdf", tmp_path / "source.png")
    settings = AppSettings(pdf_max_rendered_pixels=100)
    with pymupdf.open(str(pdf)) as doc:
        with pytest.raises(PdfProcessingError) as exc:
            render_pdf_page_to_image(doc[0], tmp_path / "pages", 1, dpi=300, limits=__import__("input.pdf_loader", fromlist=["pdf_limits_from_settings"]).pdf_limits_from_settings(settings))

    assert exc.value.code == "pdf_resource_limit_exceeded"


def test_pdf_pipeline_processes_native_pages_in_order_with_provenance(tmp_path):
    pdf = make_native_table_pdf(
        tmp_path / "multi.pdf",
        [
            [("Hemoglobin", "12", "g/dL", "10-15")],
            [("Platelets", "250", "x1000/cumm", "150-450")],
        ],
    )

    result = run_pipeline(pdf_settings(pdf, tmp_path / "out"), ocr=FakeOcr())

    assert result["document_status"] == "success"
    assert [page["page_number"] for page in result["pages"]] == [1, 2]
    assert all(row["page_number"] in {1, 2} for row in result["rows"])
    assert len({row["row_id"] for row in result["rows"]}) == len(result["rows"])
    assert result["rows"][0]["row_id"].startswith("page-0001-row-")
    assert result["rows"][-1]["row_id"].startswith("page-0002-row-")
    assert [len(page.get("rows") or []) for page in result["pages"]] == [1, 1]


def test_pdf_pipeline_one_failed_page_does_not_stop_later_pages(tmp_path, monkeypatch):
    pdf = make_native_table_pdf(tmp_path / "two.pdf", [[("Hemoglobin", "12", "g/dL", "10-15")], [("Platelets", "250", "x1000/cumm", "150-450")]])
    import pipeline

    original = pipeline.extract_tokens_from_pdf_page

    def flaky_extract(page, page_index, **kwargs):
        if page_index == 0:
            raise RuntimeError("simulated extraction failure")
        return original(page, page_index, **kwargs)

    monkeypatch.setattr(pipeline, "extract_tokens_from_pdf_page", flaky_extract)

    result = run_pipeline(pdf_settings(pdf, tmp_path / "out"), ocr=FakeOcr())

    assert result["document_status"] == "partial"
    assert result["pages"][0]["status"] == "failed"
    assert result["pages"][1]["status"] in {"success", "partial"}
    assert result["rows"]


def test_all_failed_pages_produce_failed_document_status(tmp_path, monkeypatch):
    pdf = make_native_table_pdf(tmp_path / "one.pdf", [[("Hemoglobin", "12", "g/dL", "10-15")]])
    import pipeline

    def always_fail(*args, **kwargs):
        raise RuntimeError("simulated failure")

    monkeypatch.setattr(pipeline, "extract_tokens_from_pdf_page", always_fail)

    result = run_pipeline(pdf_settings(pdf, tmp_path / "out"), ocr=FakeOcr())

    assert result["document_status"] == "failed"
    assert result["failed_page_count"] == 1


def test_blank_and_cover_pages_do_not_create_rows(tmp_path):
    pdf = make_native_pdf(tmp_path / "blank_cover.pdf", [[], ["Patient Name Only"]])

    result = run_pipeline(pdf_settings(pdf, tmp_path / "out"), ocr=FakeOcr())

    assert result["rows"] == []
    assert all(page["status"] == "skipped_empty" for page in result["pages"])


def test_scanned_pdf_uses_fake_ocr_without_paddle_initialization(tmp_path):
    pdf = make_scanned_pdf(tmp_path / "scanned.pdf", tmp_path / "scan.png")

    result = run_pipeline(pdf_settings(pdf, tmp_path / "out"), ocr=FakeOcr())

    assert result["pages"][0]["extraction_strategy"] == "ocr_rasterized_pdf"
    assert result["rows"]
    assert result["rows"][0]["source_type"] == "ocr_rasterized_pdf"


def test_mixed_page_uses_native_text_as_primary_and_does_not_duplicate(tmp_path):
    pdf = make_mixed_pdf(tmp_path / "mixed.pdf", tmp_path / "mixed.png")

    result = run_pipeline(pdf_settings(pdf, tmp_path / "out"), ocr=FakeOcr())

    assert result["pages"][0]["classification"] == "mixed_content"
    assert result["pages"][0]["extraction_strategy"] == "pdf_native_text"
    assert "mixed_content_native_text_selected" in result["pages"][0]["warnings"]


def test_pdf_json_and_html_outputs_include_page_summary(tmp_path):
    pdf = make_native_table_pdf(tmp_path / "native.pdf", [[("Hemoglobin", "12", "g/dL", "10-15")]])
    output_dir = tmp_path / "out"

    run_pipeline(pdf_settings(pdf, output_dir), ocr=FakeOcr())
    data = json.loads((output_dir / "table_rows_result.json").read_text(encoding="utf-8"))
    html = (output_dir / "table_rows_result.html").read_text(encoding="utf-8")

    assert data["document_type"] == "pdf"
    assert data["pages"]
    assert data["rows"][0]["page_number"] == 1
    assert "Document status" in html
    assert "Page 1" in html


def test_pdf_html_displays_safe_failed_page_message(tmp_path):
    html_path = tmp_path / "failed.html"
    full_result_to_html_table(
        {
            "input_path": "fixture.pdf",
            "document_status": "partial",
            "page_count": 1,
            "classification": "mixed",
            "pages": [{"page_number": 1, "status": "failed", "classification": "unknown", "errors": [{"code": "pdf_render_failed"}], "rows": []}],
            "rows": [],
        },
        html_path,
    )

    html = html_path.read_text(encoding="utf-8")
    assert "pdf_render_failed" in html
    assert "Traceback" not in html


def test_image_html_output_contract_remains_unchanged(tmp_path):
    html_path = tmp_path / "image.html"
    full_result_to_html_table({"input_path": "fixture.png", "rows": []}, html_path)

    html = html_path.read_text(encoding="utf-8")
    assert "<th>Page</th>" not in html


def test_image_json_row_contract_does_not_gain_pdf_provenance_keys():
    row = RawTableRow(
        row_id=1,
        line_id=1,
        raw_text="Hemoglobin 12 g/dL 10-15",
        bbox=[0, 0, 100, 20],
        avg_confidence=0.9,
        cells={"test_name": "Hemoglobin", "result_value": "12", "unit": "g/dL", "reference_range": "10-15", "flag": None},
        cell_tokens={},
        merge_metadata={},
        validation_metadata={},
    )

    item = rows_to_json([row])[0]

    assert "page_number" not in item
    assert "source_type" not in item
    assert "source_document_type" not in item


def test_document_classification_aggregation():
    assert document_classification(["native_text", "native_text"]) == "native_text"
    assert document_classification(["scanned_image"]) == "scanned"
    assert document_classification(["native_text", "scanned_image"]) == "mixed"
    assert document_classification(["empty", "failed"]) == "unknown"
