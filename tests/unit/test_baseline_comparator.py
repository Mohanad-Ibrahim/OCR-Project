import json
from pathlib import Path

from evaluation.baseline_comparator import compare_extraction


FIXTURES = Path(__file__).resolve().parents[1] / "fixtures"


def load_json(name: str):
    return json.loads((FIXTURES / name).read_text(encoding="utf-8"))


def test_comparator_exact_match_behavior():
    report = compare_extraction(load_json("extracted_result_exact.json"), load_json("ground_truth_minimal.json"))
    summary = report["summary"]

    assert summary["expected_row_count"] == 2
    assert summary["extracted_row_count"] == 2
    assert summary["matched_row_count"] == 2
    assert summary["complete_row_exact_match_count"] == 2
    assert summary["complete_row_exact_match_rate"] == 1.0


def test_comparator_missing_row_behavior():
    extracted = load_json("extracted_result_exact.json")
    extracted["rows"] = extracted["rows"][:1]
    extracted["postprocessing"] = extracted["postprocessing"][:1]

    report = compare_extraction(extracted, load_json("ground_truth_minimal.json"))

    assert report["summary"]["missing_row_count"] == 1
    assert report["missing_rows"][0]["expected_test"] == "Albumin"


def test_comparator_unexpected_row_behavior():
    extracted = load_json("extracted_result_exact.json")
    extracted["rows"].append(
        {
            "row_id": 2,
            "raw_text": "Unexpected 9 mg/dL",
            "cells": {
                "test_name": "Unexpected",
                "result_value": "9",
                "unit": "mg/dL",
                "reference_range": None,
            },
        }
    )

    report = compare_extraction(extracted, load_json("ground_truth_minimal.json"))

    assert report["summary"]["unexpected_row_count"] == 1
    assert report["unexpected_rows"][0]["extracted_test"] == "Unexpected"


def test_raw_ocr_mismatch_is_distinct_from_normalized_name_match():
    extracted = load_json("extracted_result_exact.json")
    extracted["postprocessing"][1]["original_cells"]["test_name"] = "ALBUMlN"

    report = compare_extraction(extracted, load_json("ground_truth_minimal.json"))
    albumin = [row for row in report["rows"] if row["expected_test"] == "Albumin"][0]

    assert albumin["test_name_status"] == "match"
    assert albumin["raw_test_name_status"] == "mismatch"
    assert "raw OCR test name differs" in albumin["warnings"][0]


def test_result_value_comparison_detects_mismatch():
    extracted = load_json("extracted_result_exact.json")
    extracted["rows"][0]["cells"]["result_value"] = "106"

    report = compare_extraction(extracted, load_json("ground_truth_minimal.json"))

    assert report["rows"][0]["result_status"] == "mismatch"
    assert report["summary"]["result_value_error_count"] == 1


def test_unit_comparison_detects_mismatch():
    extracted = load_json("extracted_result_exact.json")
    extracted["rows"][0]["cells"]["unit"] = "g/dL"

    report = compare_extraction(extracted, load_json("ground_truth_minimal.json"))

    assert report["rows"][0]["unit_status"] == "mismatch"
    assert report["summary"]["unit_error_count"] == 1


def test_reference_range_comparison_detects_mismatch():
    extracted = load_json("extracted_result_exact.json")
    extracted["rows"][0]["cells"]["reference_range"] = "70 - 99"

    report = compare_extraction(extracted, load_json("ground_truth_minimal.json"))

    assert report["rows"][0]["range_status"] == "mismatch"
    assert report["summary"]["reference_range_error_count"] == 1


def test_explicit_alias_can_match_without_counting_fuzzy_success():
    extracted = load_json("extracted_result_exact.json")
    extracted["rows"][0]["cells"]["test_name"] = "Blood Glucose"
    extracted["postprocessing"][0]["original_cells"]["test_name"] = "Blood Glucose"

    report = compare_extraction(extracted, load_json("ground_truth_minimal.json"))

    assert report["rows"][0]["matched_by"] == "explicit_ground_truth_alias"
    assert report["rows"][0]["test_name_status"] == "mismatch"

