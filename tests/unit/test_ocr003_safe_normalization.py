import json
from pathlib import Path

import pytest

from core.models import RawTableRow
from postprocessing.normalizers import normalize_lab_test_name
from postprocessing.row_postprocessor import postprocess_row, postprocess_rows
from postprocessing.row_roles import classify_row_role


BASELINE = Path("manual_baseline_output") / "20260719_003800_3b7c7e52"


@pytest.mark.parametrize(
    ("raw_name", "expected"),
    [
        ("ALBUMIN", "Albumin"),
        ("A/G RATIO", "Albumin/Globulin Ratio"),
        ("INORGANIC PHOSPHORUS", "Inorganic Phosphorus"),
        ("Haemotocrit", "Hematocrit"),
        ("PACKED CELLS VOLUME", "Hematocrit"),
        ("MCHC", "Mean Corpuscular Hemoglobin Concentration"),
        ("MCHC(MEAN CELL HB", "Mean Corpuscular Hemoglobin Concentration"),
    ],
)
def test_safe_exact_and_explicit_normalization(raw_name, expected):
    normalized, meta = normalize_lab_test_name(raw_name)

    assert normalized == expected
    assert meta["canonical_value"] == expected
    assert meta["normalization_status"] in {"exact", "alias_exact", "context_exact"}
    assert meta["match_score"] == 1.0


@pytest.mark.parametrize(
    ("raw_name", "unit", "expected"),
    [
        ("Neutrophils", "%", "Neutrophils Percentage"),
        ("Lymphocytes", "%", "Lymphocytes Percentage"),
        ("Monocytes", "%", "Monocytes Percentage"),
        ("Eosinophils", "%", "Eosinophils Percentage"),
        ("Basophils", "%", "Basophils Percentage"),
        ("Neutrophils #", None, "Absolute Neutrophil Count"),
        ("Lymphocytes #", None, "Absolute Lymphocyte Count"),
        ("Monocytes #", None, "Absolute Monocyte Count"),
        ("Eosinophils #", None, "Absolute Eosinophil Count"),
        ("Basophils #", None, "Absolute Basophil Count"),
        ("Neutrophils", "x1000/cumm", "Absolute Neutrophil Count"),
        ("Lymphocytes", "x1000/cumm", "Absolute Lymphocyte Count"),
        ("Monocytes", "x1000/cumm", "Absolute Monocyte Count"),
        ("Eosinophils", "x1000/cumm", "Absolute Eosinophil Count"),
        ("Basophils", "x1000/cumm", "Absolute Basophil Count"),
    ],
)
def test_differential_percentage_vs_absolute_context(raw_name, unit, expected):
    normalized, meta = normalize_lab_test_name(raw_name, unit_text=unit)

    assert normalized == expected
    assert meta["normalization_status"] == "context_exact"


@pytest.mark.parametrize(
    "raw_name",
    [
        "MORPHOLOGICAL EVALUATION",
        "DIFFERENTIAL COUNT",
        "Comments / Anisocytosis",
        "End Of Report",
        "-:.",
        "",
    ],
)
def test_non_result_names_are_rejected_before_medical_normalization(raw_name):
    normalized, meta = normalize_lab_test_name(raw_name)

    assert meta["normalization_status"] == "rejected_non_result"
    assert normalized in {None, raw_name}


def test_low_fuzzy_score_does_not_produce_canonical_name():
    normalized, meta = normalize_lab_test_name("XYZ OCR ARTIFACT")

    assert normalized == "XYZ OCR ARTIFACT"
    assert meta["normalization_status"] == "unresolved"
    assert meta["canonical_value"] == "XYZ OCR ARTIFACT"


def test_low_confidence_candidate_is_not_fuzzy_normalized():
    normalized, meta = normalize_lab_test_name("Hemoglobn", confidence=0.2)

    assert normalized == "Hemoglobn"
    assert meta["normalization_status"] == "unresolved"
    assert meta["match_method"] == "unresolved_low_confidence"


def test_exact_alias_beats_fuzzy_alternatives():
    normalized, meta = normalize_lab_test_name("ALBUMIN")

    assert normalized == "Albumin"
    assert normalized != "Albumin/Globulin Ratio"
    assert meta["normalization_status"] == "exact"


def test_unresolved_raw_name_is_preserved():
    normalized, meta = normalize_lab_test_name("Unlisted Real Test")

    assert normalized == "Unlisted Real Test"
    assert meta["raw_value"] == "Unlisted Real Test"
    assert meta["normalization_status"] == "unresolved"


def test_legitimate_row_with_missing_range_or_unit_is_not_rejected():
    role, warnings = classify_row_role(test_name="A/G RATIO", result_value="1.21")

    assert role == "medical_result"
    assert warnings == []


def make_row(row_id, cells, raw_text=None, confidence=0.99):
    return RawTableRow(
        row_id=row_id,
        line_id=row_id,
        raw_text=raw_text or " ".join(str(value) for value in cells.values() if value),
        bbox=[0, 0, 1, 1],
        avg_confidence=confidence,
        cells=cells,
        cell_tokens={key: [] for key in cells},
    )


def test_postprocess_filters_non_result_rows_but_preserves_metadata():
    rows = [
        make_row(0, {"test_name": "MORPHOLOGICAL EVALUATION", "result_value": "-:.", "unit": None, "reference_range": None}, confidence=0.35),
        make_row(1, {"test_name": "ALBUMIN", "result_value": "3.82", "unit": "g/dl", "reference_range": "3.5 to 5.0"}),
    ]

    processed, metadata = postprocess_rows(rows)

    assert [row.cells["test_name"] for row in processed] == ["Albumin"]
    assert metadata[0]["rejected"] is True
    assert metadata[0]["corrections"]["test_name"]["normalization_status"] == "rejected_non_result"
    assert metadata[1]["rejected"] is False


def load_baseline_document(document_id):
    path = BASELINE / document_id / "extracted_result.json"
    if not path.exists():
        pytest.skip(f"OCR-002 baseline output not available: {path}")
    return json.loads(path.read_text(encoding="utf-8"))


def rows_from_baseline(document_id):
    data = load_baseline_document(document_id)
    metadata_by_row_id = {item["row_id"]: item for item in data.get("postprocessing", [])}
    rows = []
    for row in data["rows"]:
        meta = metadata_by_row_id[row["row_id"]]
        rows.append(
            make_row(
                row["row_id"],
                dict(meta["original_cells"]),
                raw_text=row["raw_text"],
                confidence=row.get("avg_confidence"),
            )
        )
    return rows


def test_regression_renal_albumin_and_inorganic_phosphorus_from_baseline():
    processed, _ = postprocess_rows(rows_from_baseline("renal_01"))
    by_raw = {row.cells["test_name"]: row for row in processed}
    normalized_by_raw = {
        row.raw_text.split(" ")[0]: row.cells["test_name"]
        for row in processed
    }

    assert normalized_by_raw["ALBUMIN"] == "Albumin"
    assert by_raw["Inorganic Phosphorus"].cells["test_name"] == "Inorganic Phosphorus"


def test_regression_cbc01_mchc_and_morphological_noise_from_baseline():
    processed, metadata = postprocess_rows(rows_from_baseline("cbc_01"))
    names = [row.cells["test_name"] for row in processed]

    assert "Mean Corpuscular Hemoglobin Concentration" in names
    assert "Islet Cell Antibodies" not in names
    assert any(item["rejected"] and item["original_cells"].get("test_name") == "MORPHOLOGICAL EVALUATION" for item in metadata)


def test_regression_cbc02_haemotocrit_absolute_counts_and_comments_from_baseline():
    processed, metadata = postprocess_rows(rows_from_baseline("cbc_02"))
    names = [row.cells["test_name"] for row in processed]

    assert "Hematocrit" in names
    assert "Serum Creatinine" not in names
    for expected in [
        "Absolute Neutrophil Count",
        "Absolute Lymphocyte Count",
        "Absolute Monocyte Count",
        "Absolute Eosinophil Count",
        "Absolute Basophil Count",
    ]:
        assert expected in names
    assert "Comments" not in names
    assert any(item["rejected"] and item["original_cells"].get("test_name") == "Comments" for item in metadata)
