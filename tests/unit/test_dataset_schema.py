import json
from pathlib import Path


ROOT = Path(__file__).resolve().parents[2]
DATASET = ROOT / "manual_dataset"


def load_json(path: Path):
    return json.loads(path.read_text(encoding="utf-8"))


def test_manifest_loads_expected_documents():
    manifest = load_json(DATASET / "manifest.json")
    ids = [item["document_id"] for item in manifest["documents"]]

    assert ids == ["renal_01", "cbc_01", "cbc_02", "cbc_03"]
    for item in manifest["documents"]:
        assert "expected_header_aliases" in item
        assert "expected_special_cases" in item


def test_ground_truth_schema_files_are_valid():
    required_fields = {
        "row_id",
        "row_type",
        "test_name_raw",
        "test_name_canonical",
        "result_value_raw",
        "result_value_numeric",
        "reference_range_raw",
        "reference_low",
        "reference_high",
        "unit_raw",
        "unit_canonical",
        "flag",
        "optional_fields",
        "needs_manual_confirmation",
        "reviewer_notes",
    }

    for document_id in ["renal_01", "cbc_01", "cbc_02", "cbc_03"]:
        ground_truth = load_json(DATASET / "ground_truth" / f"{document_id}.json")
        assert ground_truth["document_id"] == document_id
        assert ground_truth["pages"]

        rows = []
        for page in ground_truth["pages"]:
            assert "section_headings" in page
            for section in page["table_sections"]:
                rows.extend(section["rows"])

        assert rows
        for row in rows:
            assert required_fields <= set(row)


def test_renal_ground_truth_preserves_required_rows():
    ground_truth = load_json(DATASET / "ground_truth" / "renal_01.json")
    rows = [
        row
        for page in ground_truth["pages"]
        for section in page["table_sections"]
        for row in section["rows"]
    ]
    names = {row["test_name_canonical"]: row for row in rows}

    assert names["Blood Urea Nitrogen"]["reference_range_raw"] == "5-20"
    assert "Albumin" in names
    assert "Inorganic Phosphorus" in names
    assert "A/G Ratio" in names
    assert names["A/G Ratio"]["reference_range_raw"] is None
    assert names["A/G Ratio"]["unit_raw"] is None

