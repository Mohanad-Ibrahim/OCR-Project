from __future__ import annotations

import re
from difflib import SequenceMatcher
from pathlib import Path
from typing import Any


def load_json(path: str | Path) -> dict[str, Any]:
    import json

    return json.loads(Path(path).read_text(encoding="utf-8"))


def normalize_for_compare(value: Any) -> str:
    if value is None:
        return ""

    text = str(value).strip().casefold()
    text = re.sub(r"\s+", " ", text)
    return text


def normalize_number_for_compare(value: Any) -> str:
    if value is None:
        return ""

    text = str(value).strip()
    text = text.replace(",", ".")
    text = re.sub(r"\s+", "", text)

    try:
        number = float(text)
    except ValueError:
        return normalize_for_compare(value)

    return f"{number:.8f}".rstrip("0").rstrip(".")


def flatten_ground_truth_rows(ground_truth: dict[str, Any]) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []

    for page in ground_truth.get("pages", []):
        for section in page.get("table_sections", []):
            for row in section.get("rows", []):
                if row.get("row_type", "result") == "result":
                    row_copy = dict(row)
                    row_copy["section_id"] = section.get("section_id")
                    row_copy["section_title"] = section.get("title")
                    rows.append(row_copy)

    return rows


def _postprocessing_by_row_id(extracted_result: dict[str, Any]) -> dict[int, dict[str, Any]]:
    metadata = {}
    for item in extracted_result.get("postprocessing", []) or []:
        row_id = item.get("row_id")
        if row_id is not None:
            metadata[int(row_id)] = item
    return metadata


def flatten_extracted_rows(extracted_result: dict[str, Any] | list[dict[str, Any]]) -> list[dict[str, Any]]:
    if isinstance(extracted_result, list):
        source_rows = extracted_result
        metadata = {}
    else:
        source_rows = extracted_result.get("rows", []) or []
        metadata = _postprocessing_by_row_id(extracted_result)

    rows: list[dict[str, Any]] = []

    for index, row in enumerate(source_rows):
        row_id = row.get("row_id", index)
        cells = row.get("cells", {}) or {}
        row_meta = metadata.get(int(row_id), {}) if row_id is not None else {}
        original_cells = row_meta.get("original_cells", {}) or {}

        rows.append(
            {
                "row_id": row_id,
                "raw_text": row.get("raw_text"),
                "cells": cells,
                "original_cells": original_cells,
                "raw_test_name": original_cells.get("test_name") or cells.get("test_name"),
                "normalized_test_name": cells.get("test_name"),
                "raw_result_value": original_cells.get("result_value") or cells.get("result_value"),
                "normalized_result_value": cells.get("result_value"),
                "raw_unit": original_cells.get("unit") or cells.get("unit"),
                "normalized_unit": cells.get("unit"),
                "raw_reference_range": original_cells.get("reference_range") or cells.get("reference_range"),
                "normalized_reference_range": cells.get("reference_range"),
            }
        )

    return rows


def _gt_candidate_names(row: dict[str, Any]) -> dict[str, list[str]]:
    return {
        "canonical": [row.get("test_name_canonical")],
        "raw": [row.get("test_name_raw")],
        "aliases": row.get("aliases", []) or [],
    }


def _extracted_names(row: dict[str, Any]) -> dict[str, str]:
    return {
        "normalized": normalize_for_compare(row.get("normalized_test_name")),
        "raw": normalize_for_compare(row.get("raw_test_name")),
    }


def _find_exact_match(gt_row: dict[str, Any], candidates: list[dict[str, Any]], used_indexes: set[int]) -> tuple[int | None, str | None]:
    gt_names = _gt_candidate_names(gt_row)

    for idx, extracted in enumerate(candidates):
        if idx in used_indexes:
            continue
        names = _extracted_names(extracted)
        for expected in gt_names["canonical"]:
            if normalize_for_compare(expected) and normalize_for_compare(expected) == names["normalized"]:
                return idx, "exact_normalized_test_name"

    for idx, extracted in enumerate(candidates):
        if idx in used_indexes:
            continue
        names = _extracted_names(extracted)
        for expected in gt_names["raw"]:
            if normalize_for_compare(expected) and normalize_for_compare(expected) == names["raw"]:
                return idx, "exact_raw_test_name"

    for idx, extracted in enumerate(candidates):
        if idx in used_indexes:
            continue
        names = _extracted_names(extracted)
        for alias in gt_names["aliases"]:
            alias_key = normalize_for_compare(alias)
            if alias_key and alias_key in {names["normalized"], names["raw"]}:
                return idx, "explicit_ground_truth_alias"

    return None, None


def _best_fuzzy_suggestion(gt_row: dict[str, Any], candidates: list[dict[str, Any]], used_indexes: set[int]) -> dict[str, Any] | None:
    expected_values = [
        normalize_for_compare(value)
        for group in _gt_candidate_names(gt_row).values()
        for value in group
        if normalize_for_compare(value)
    ]
    if not expected_values:
        return None

    best: dict[str, Any] | None = None
    for idx, extracted in enumerate(candidates):
        if idx in used_indexes:
            continue
        names = _extracted_names(extracted)
        extracted_values = [value for value in names.values() if value]
        for expected in expected_values:
            for actual in extracted_values:
                score = SequenceMatcher(None, expected, actual).ratio()
                if best is None or score > best["score"]:
                    best = {
                        "extracted_index": idx,
                        "extracted_test": extracted.get("normalized_test_name") or extracted.get("raw_test_name"),
                        "score": round(score, 4),
                    }

    return best


def _status(expected: Any, actual: Any, *, numeric: bool = False) -> str:
    if expected is None and actual in (None, ""):
        return "both_missing"
    if expected is None and actual not in (None, ""):
        return "field_incorrectly_populated"
    if expected is not None and actual in (None, ""):
        return "field_missing"

    if numeric:
        return "match" if normalize_number_for_compare(expected) == normalize_number_for_compare(actual) else "mismatch"

    return "match" if normalize_for_compare(expected) == normalize_for_compare(actual) else "mismatch"


def _compare_row_fields(gt_row: dict[str, Any], extracted_row: dict[str, Any], matched_by: str) -> dict[str, Any]:
    normalized_status = _status(gt_row.get("test_name_canonical"), extracted_row.get("normalized_test_name"))
    raw_status = _status(gt_row.get("test_name_raw"), extracted_row.get("raw_test_name"))
    result_status = _status(gt_row.get("result_value_raw"), extracted_row.get("normalized_result_value"), numeric=True)
    unit_status = _status(gt_row.get("unit_raw"), extracted_row.get("normalized_unit"))
    range_status = _status(gt_row.get("reference_range_raw"), extracted_row.get("normalized_reference_range"))

    complete_status = "match"
    if any(status not in {"match", "both_missing"} for status in [normalized_status, result_status, unit_status, range_status]):
        complete_status = "mismatch"

    warnings = []
    if matched_by == "exact_normalized_test_name" and raw_status != "match":
        warnings.append("normalized name matched but raw OCR test name differs")
    if normalized_status != "match":
        warnings.append("normalized test-name mismatch")

    return {
        "expected_row_id": gt_row.get("row_id"),
        "extracted_row_id": extracted_row.get("row_id"),
        "expected_test": gt_row.get("test_name_canonical"),
        "expected_raw_test": gt_row.get("test_name_raw"),
        "extracted_test": extracted_row.get("normalized_test_name"),
        "extracted_raw_test": extracted_row.get("raw_test_name"),
        "matched_by": matched_by,
        "raw_test_name_status": raw_status,
        "test_name_status": normalized_status,
        "result_status": result_status,
        "unit_status": unit_status,
        "range_status": range_status,
        "complete_row_status": complete_status,
        "warnings": warnings,
    }


def compare_extraction(
    extracted_result: dict[str, Any] | list[dict[str, Any]],
    ground_truth: dict[str, Any],
) -> dict[str, Any]:
    expected_rows = flatten_ground_truth_rows(ground_truth)
    extracted_rows = flatten_extracted_rows(extracted_result)

    used_extracted: set[int] = set()
    row_results: list[dict[str, Any]] = []
    missing_rows: list[dict[str, Any]] = []

    for gt_row in expected_rows:
        matched_index, matched_by = _find_exact_match(gt_row, extracted_rows, used_extracted)
        if matched_index is None:
            suggestion = _best_fuzzy_suggestion(gt_row, extracted_rows, used_extracted)
            missing_rows.append(
                {
                    "expected_row_id": gt_row.get("row_id"),
                    "expected_test": gt_row.get("test_name_canonical"),
                    "expected_raw_test": gt_row.get("test_name_raw"),
                    "reason": "missing_row",
                    "diagnostic_fuzzy_suggestion": suggestion,
                }
            )
            continue

        used_extracted.add(matched_index)
        row_results.append(_compare_row_fields(gt_row, extracted_rows[matched_index], matched_by or "unknown"))

    unexpected_rows = [
        {
            "extracted_row_id": row.get("row_id"),
            "extracted_test": row.get("normalized_test_name"),
            "extracted_raw_test": row.get("raw_test_name"),
            "raw_text": row.get("raw_text"),
            "reason": "unexpected_row",
        }
        for idx, row in enumerate(extracted_rows)
        if idx not in used_extracted
    ]

    summary = _build_summary(expected_rows, extracted_rows, row_results, missing_rows, unexpected_rows)

    return {
        "document_id": ground_truth.get("document_id"),
        "summary": summary,
        "rows": row_results,
        "missing_rows": missing_rows,
        "unexpected_rows": unexpected_rows,
    }


def _rate(numerator: int, denominator: int) -> float | None:
    if denominator == 0:
        return None
    return round(numerator / denominator, 4)


def _build_summary(
    expected_rows: list[dict[str, Any]],
    extracted_rows: list[dict[str, Any]],
    row_results: list[dict[str, Any]],
    missing_rows: list[dict[str, Any]],
    unexpected_rows: list[dict[str, Any]],
) -> dict[str, Any]:
    matched_count = len(row_results)
    expected_count = len(expected_rows)

    test_name_matches = sum(1 for row in row_results if row["test_name_status"] == "match")
    result_matches = sum(1 for row in row_results if row["result_status"] in {"match", "both_missing"})
    unit_matches = sum(1 for row in row_results if row["unit_status"] in {"match", "both_missing"})
    range_matches = sum(1 for row in row_results if row["range_status"] in {"match", "both_missing"})
    complete_matches = sum(1 for row in row_results if row["complete_row_status"] == "match")

    return {
        "expected_row_count": expected_count,
        "extracted_row_count": len(extracted_rows),
        "matched_row_count": matched_count,
        "missing_row_count": len(missing_rows),
        "unexpected_row_count": len(unexpected_rows),
        "complete_row_exact_match_count": complete_matches,
        "test_name_error_count": matched_count - test_name_matches,
        "result_value_error_count": matched_count - result_matches,
        "unit_error_count": matched_count - unit_matches,
        "reference_range_error_count": matched_count - range_matches,
        "test_name_exact_match_rate": _rate(test_name_matches, expected_count),
        "result_value_exact_match_rate": _rate(result_matches, expected_count),
        "unit_exact_match_rate": _rate(unit_matches, expected_count),
        "reference_range_exact_match_rate": _rate(range_matches, expected_count),
        "complete_row_exact_match_rate": _rate(complete_matches, expected_count),
        "expected_row_recall": _rate(matched_count, expected_count),
    }


def compare_files(extracted_result_path: str | Path, ground_truth_path: str | Path) -> dict[str, Any]:
    return compare_extraction(load_json(extracted_result_path), load_json(ground_truth_path))
