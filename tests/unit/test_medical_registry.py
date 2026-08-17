import copy
import json
from pathlib import Path

import pytest

from medical_registry.loader import (
    MedicalRegistryValidationError,
    build_medical_registry,
    get_default_registry,
)
from postprocessing.normalizers import normalize_lab_test_name


# OCR and KBS are sibling services in this monorepo; the KBS test catalog is read
# directly as data (not imported as a KBS module) so this cross-catalog check has no
# runtime dependency on KBS's own Python environment.
KBS_KNOWLEDGE_BASE = Path(__file__).resolve().parents[3] / "kbs" / "knowledge_base"


def _kbs_test_ids():
    ids = set()
    for filename in ("tests.json", "liver_tests.json"):
        path = KBS_KNOWLEDGE_BASE / filename
        if not path.exists():
            pytest.skip(f"KBS knowledge base not available at {path}")
        ids.update(json.loads(path.read_text(encoding="utf-8")))
    return ids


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


# -- kbs_test_id contract: every populated OCR kbs_test_id is a real KBS analyte ----
#
# Background: OCR's medical_registry cross-references its own tests against KBS's
# canonical analyte IDs (kbs_test_id) so a downstream consumer (Laravel) can forward
# OCR's already-resolved identity to KBS as a hint. If a kbs_test_id were ever wrong,
# stale, or duplicated, Laravel would forward a hint that KBS's own catalog-existence
# check would reject outright (see kbs/core/observations.py::resolve_analyte_identity),
# silently defeating the hint mechanism for that analyte. These tests catch that class
# of error at the source instead of at first live use.

def test_every_populated_kbs_test_id_exists_in_the_kbs_catalog():
    kbs_ids = _kbs_test_ids()
    registry = get_default_registry()
    for test in registry.enabled_tests:
        if test.kbs_test_id is None:
            continue
        assert test.kbs_test_id in kbs_ids, (
            f"{test.test_code}: kbs_test_id {test.kbs_test_id!r} is not a real KBS analyte id"
        )


def test_kbs_test_id_mapping_is_one_to_one_no_two_ocr_tests_share_one_kbs_id():
    registry = get_default_registry()
    seen = {}
    for test in registry.enabled_tests:
        if test.kbs_test_id is None:
            continue
        assert test.kbs_test_id not in seen, (
            f"kbs_test_id {test.kbs_test_id!r} is claimed by both "
            f"{seen[test.kbs_test_id]!r} and {test.test_code!r}"
        )
        seen[test.kbs_test_id] = test.test_code


def test_wbc_and_rbc_kbs_test_ids_are_exactly_wbc_and_rbc():
    # The specific mapping the report #35 regression depends on end to end.
    registry = get_default_registry()
    by_code = registry.indexes.by_test_code
    assert by_code["CBC_WBC"].kbs_test_id == "wbc"
    assert by_code["CBC_RBC"].kbs_test_id == "rbc"


@pytest.mark.parametrize(
    ("raw_name", "unit_text", "expected_kbs_test_id"),
    [
        ("WBC Count", "*10^3/uL", "wbc"),
        ("RBC Count", "*10^6/uL", "rbc"),
        ("Lymphocytes", "%", "lymphocytes_percent"),
    ],
)
def test_kbs_test_id_is_populated_for_the_real_report_35_regressions(raw_name, unit_text, expected_kbs_test_id):
    _, meta = normalize_lab_test_name(raw_name, unit_text=unit_text)
    assert meta["kbs_test_id"] == expected_kbs_test_id


def test_kbs_test_id_is_none_when_a_row_is_rejected_or_unresolved():
    # A label that cannot be resolved to any registry test must never carry a stale
    # or fabricated kbs_test_id forward.
    _, meta = normalize_lab_test_name("Definitely Not A Real Lab Test Xyzzy")
    assert meta["normalization_status"] == "unresolved"
    assert meta["kbs_test_id"] is None
