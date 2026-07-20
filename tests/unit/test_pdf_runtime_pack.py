import json
from pathlib import Path

import pymupdf

from runtime_pdf_test_pack.generate_pdf_test_pack import PDF_FILENAMES, generate_pack
from runtime_pdf_test_pack.run_pdf_test_pack import compare_to_manifest, discover_pdfs, output_dir_for_pdf


def test_generator_creates_all_expected_pdfs(tmp_path):
    summary = generate_pack(tmp_path / "runtime_pdf_test_pack")
    generated_dir = Path(summary["generated_dir"])

    assert [item["file_name"] for item in summary["pdfs"]] == PDF_FILENAMES
    assert all((generated_dir / name).exists() for name in PDF_FILENAMES)


def test_generated_pdfs_have_valid_pdf_signatures(tmp_path):
    generated_dir = Path(generate_pack(tmp_path / "runtime_pdf_test_pack")["generated_dir"])

    for name in PDF_FILENAMES:
        assert (generated_dir / name).read_bytes().startswith(b"%PDF-")


def test_expected_manifest_contains_all_pdfs(tmp_path):
    generated_dir = Path(generate_pack(tmp_path / "runtime_pdf_test_pack")["generated_dir"])
    manifest = json.loads((generated_dir / "expected_manifest.json").read_text(encoding="utf-8"))

    assert list(manifest.keys()) == PDF_FILENAMES


def test_multi_page_pdf_has_expected_page_count(tmp_path):
    generated_dir = Path(generate_pack(tmp_path / "runtime_pdf_test_pack")["generated_dir"])

    with pymupdf.open(str(generated_dir / "mixed_multi_page.pdf")) as doc:
        assert doc.page_count == 4


def test_generated_output_paths_are_deterministic(tmp_path):
    output_root = tmp_path / "runtime_pdf_test_pack" / "generated_outputs"
    pdf_path = tmp_path / "runtime_pdf_test_pack" / "generated_inputs" / "native_english_single.pdf"

    assert output_dir_for_pdf(output_root, pdf_path) == output_root / "native_english_single"


def test_arabic_strings_in_manifest_remain_logical_unicode(tmp_path):
    generated_dir = Path(generate_pack(tmp_path / "runtime_pdf_test_pack")["generated_dir"])
    manifest = json.loads((generated_dir / "expected_manifest.json").read_text(encoding="utf-8"))
    arabic_rows = manifest["scanned_arabic_single.pdf"]["expected_arabic_rows_logical"]

    assert "سكر الدم الصائم" in arabic_rows
    assert "مئاصلا مدلا ركس" not in arabic_rows


def test_runner_discovery_order_is_deterministic(tmp_path):
    pack_dir = tmp_path / "runtime_pdf_test_pack"
    generated_dir = Path(generate_pack(pack_dir)["generated_dir"])

    assert [path.name for path in discover_pdfs(generated_dir)] == PDF_FILENAMES


def test_summary_comparison_marks_structurally_valid_fake_result_as_pass():
    expected = {
        "expected_document_classification": "native_text",
        "expected_page_count": 1,
        "expected_page_classifications": ["native_text"],
        "expected_page_statuses": [["success"]],
        "expected_min_rows": 1,
        "expected_source_types": ["pdf_native_text"],
    }
    result = {
        "classification": "native_text",
        "page_count": 1,
        "pages": [{"page_number": 1, "classification": "native_text", "status": "success", "rows": [{"row_id": "page-0001-row-0001"}]}],
        "rows": [{"row_id": "page-0001-row-0001", "page_number": 1, "source_type": "pdf_native_text"}],
    }

    assert compare_to_manifest("native.pdf", expected, result)["label"] == "PASS"


def test_empty_page_assertion_rejects_invented_rows():
    expected = {
        "expected_document_classification": "native_text",
        "expected_page_count": 2,
        "expected_page_classifications": ["native_text", "empty"],
        "expected_page_statuses": [["success"], ["skipped_empty"]],
        "expected_min_rows": 1,
        "expected_source_types": ["pdf_native_text"],
        "expected_empty_pages": [2],
    }
    result = {
        "classification": "native_text",
        "page_count": 2,
        "pages": [
            {"page_number": 1, "classification": "native_text", "status": "success", "rows": [{"row_id": "page-0001-row-0001"}]},
            {"page_number": 2, "classification": "empty", "status": "skipped_empty", "rows": [{"row_id": "page-0002-row-0001"}]},
        ],
        "rows": [
            {"row_id": "page-0001-row-0001", "page_number": 1, "source_type": "pdf_native_text"},
            {"row_id": "page-0002-row-0001", "page_number": 2, "source_type": "pdf_native_text"},
        ],
    }

    comparison = compare_to_manifest("edge.pdf", expected, result)

    assert comparison["label"] == "FAIL"
    assert any("empty/non-table page 2" in failure for failure in comparison["failures"])


def test_generator_rerun_does_not_delete_files_outside_pack(tmp_path):
    pack_dir = tmp_path / "runtime_pdf_test_pack"
    outside = tmp_path / "outside.txt"
    outside.write_text("keep", encoding="utf-8")

    generate_pack(pack_dir)
    stale = pack_dir / "generated_inputs" / "stale.txt"
    stale.write_text("remove", encoding="utf-8")
    generate_pack(pack_dir)

    assert outside.read_text(encoding="utf-8") == "keep"
    assert not stale.exists()
