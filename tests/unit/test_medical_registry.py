import copy
import json
from pathlib import Path

import pytest

from core.models import RawTableRow
from medical_registry.loader import (
    MedicalRegistryValidationError,
    build_medical_registry,
    get_default_registry,
)
from postprocessing.normalizers import normalize_lab_test_name
from postprocessing.row_postprocessor import postprocess_rows


BASELINE = Path("manual_baseline_output") / "20260719_003800_3b7c7e52"


def minimal_registry(test_overrides=None):
    test = {
        "test_code": "TEST_ALPHA",
        "canonical_name": "Alpha Test",
        "category": "Fixture",
        "aliases": ["ALPHA"],
        "compact_aliases": [],
        "expected_unit_families": ["mass_concentration"],
        "result_kind": "numeric",
        "context_rules": {},
        "notes": "",
        "enabled": True,
    }
    if test_overrides:
        test.update(test_overrides)
    return {
        "schema_version": "1.0",
        "tests": [test],
    }


def test_valid_registry_loads():
    registry = build_medical_registry(minimal_registry())

    assert registry.schema_version == "1.0"
    assert len(registry.enabled_tests) == 1
    assert registry.indexes.by_test_code["TEST_ALPHA"].canonical_name == "Alpha Test"


def test_duplicate_test_code_fails():
    data = minimal_registry()
    duplicate = copy.deepcopy(data["tests"][0])
    duplicate["canonical_name"] = "Beta Test"
    duplicate["aliases"] = ["BETA"]
    data["tests"].append(duplicate)

    with pytest.raises(MedicalRegistryValidationError, match="duplicate test_code"):
        build_medical_registry(data)


def test_duplicate_canonical_name_fails():
    data = minimal_registry()
    duplicate = copy.deepcopy(data["tests"][0])
    duplicate["test_code"] = "TEST_BETA"
    duplicate["aliases"] = ["BETA"]
    data["tests"].append(duplicate)

    with pytest.raises(MedicalRegistryValidationError, match="duplicate canonical name"):
        build_medical_registry(data)


def test_duplicate_alias_conflict_fails():
    data = minimal_registry()
    duplicate = copy.deepcopy(data["tests"][0])
    duplicate["test_code"] = "TEST_BETA"
    duplicate["canonical_name"] = "Beta Test"
    duplicate["aliases"] = ["ALPHA"]
    data["tests"].append(duplicate)

    with pytest.raises(MedicalRegistryValidationError, match="duplicate"):
        build_medical_registry(data)


@pytest.mark.parametrize(
    "aliases",
    [
        [""],
        ["  "],
    ],
)
def test_empty_alias_fails(aliases):
    with pytest.raises(MedicalRegistryValidationError, match="empty alias"):
        build_medical_registry(minimal_registry({"aliases": aliases}))


def test_punctuation_only_alias_fails():
    with pytest.raises(MedicalRegistryValidationError, match="punctuation-only alias"):
        build_medical_registry(minimal_registry({"aliases": ["-:."]}))


def test_missing_required_field_fails():
    data = minimal_registry()
    del data["tests"][0]["aliases"]

    with pytest.raises(MedicalRegistryValidationError, match="missing required fields"):
        build_medical_registry(data)


def test_unsupported_schema_version_fails():
    data = minimal_registry()
    data["schema_version"] = "2.0"

    with pytest.raises(MedicalRegistryValidationError, match="unsupported schema_version"):
        build_medical_registry(data)


@pytest.mark.parametrize(
    ("raw_name", "expected", "test_code"),
    [
        ("TOTAL ERYTHROCYTE (RBC) COUNT", "Red Blood Cells", "CBC_RBC"),
        ("RBCCOUNT", "Red Blood Cells", "CBC_RBC"),
        ("TOTAL WBC COUNT", "White Blood Cells / Leukocytes", "CBC_WBC"),
        ("WBCCOUNT", "White Blood Cells / Leukocytes", "CBC_WBC"),
        ("RDW(RED CELL DISTRIBUTION", "Red Cell Distribution Width (Coefficient of Variation)", "CBC_RDW_CV"),
        ("ALBUMIN", "Albumin", "RENAL_ALBUMIN"),
        ("A/G RATIO", "Albumin/Globulin Ratio", "RENAL_AG_RATIO"),
        ("INORGANIC PHOSPHORUS", "Inorganic Phosphorus", "RENAL_INORGANIC_PHOSPHORUS"),
        ("HAEMOTOCRIT", "Hematocrit", "CBC_HCT"),
        ("MCHC(MEAN CELL HB", "Mean Corpuscular Hemoglobin Concentration", "CBC_MCHC"),
    ],
)
def test_registry_exact_aliases(raw_name, expected, test_code):
    normalized, meta = normalize_lab_test_name(raw_name)

    assert normalized == expected
    assert meta["test_code"] == test_code
    assert meta["normalization_status"] in {"exact", "alias_exact"}
    assert meta["match_score"] == 1.0


def test_extensible_crp_fixture_resolves_without_code_changes():
    data = minimal_registry(
        {
            "test_code": "INFLAMMATION_CRP",
            "canonical_name": "C-Reactive Protein",
            "category": "Inflammation",
            "aliases": ["CRP", "C REACTIVE PROTEIN", "C-REACTIVE PROTEIN"],
            "compact_aliases": ["CREACTIVEPROTEIN"],
            "expected_unit_families": ["mass_concentration"],
            "result_kind": "numeric",
        }
    )
    registry = build_medical_registry(data)

    for raw_name in ["CRP", "C-REACTIVE PROTEIN", "CREACTIVEPROTEIN"]:
        normalized, meta = normalize_lab_test_name(raw_name, registry=registry)
        assert normalized == "C-Reactive Protein"
        assert meta["test_code"] == "INFLAMMATION_CRP"


def test_default_registry_is_cached():
    assert get_default_registry() is get_default_registry()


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


def rows_from_baseline(document_id):
    path = BASELINE / document_id / "extracted_result.json"
    if not path.exists():
        pytest.skip(f"OCR-002 baseline output not available: {path}")

    data = json.loads(path.read_text(encoding="utf-8"))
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


def test_baseline_cbc01_registry_alias_regressions():
    processed, metadata = postprocess_rows(rows_from_baseline("cbc_01"))
    names = [row.cells["test_name"] for row in processed]

    assert "Red Blood Cells" in names
    assert "White Blood Cells / Leukocytes" in names
    assert "Mean Corpuscular Hemoglobin Concentration" in names
    assert "Red Cell Distribution Width (Coefficient of Variation)" in names
    assert any(item["rejected"] and item["original_cells"].get("test_name") == "MORPHOLOGICAL EVALUATION" for item in metadata)


def test_baseline_cbc03_compact_alias_regressions_without_fabrication():
    processed, _ = postprocess_rows(rows_from_baseline("cbc_03"))
    names = [row.cells["test_name"] for row in processed]

    assert "Red Blood Cells" in names
    assert "White Blood Cells / Leukocytes" in names
    assert "Mean Corpuscular Volume" not in names
    assert "Mean Corpuscular Hemoglobin" not in names
    assert "Platelets" not in names
