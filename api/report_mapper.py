from __future__ import annotations

import re
from typing import Any


def _parsed_scalar(field: dict[str, Any]) -> Any:
    parsed = field.get("parsed")
    if not isinstance(parsed, dict):
        return parsed
    kind = parsed.get("kind")
    if kind in {"numeric", "text"}:
        return parsed.get("value")
    if kind == "ratio":
        left = parsed.get("left")
        right = parsed.get("right")
        separator = parsed.get("separator") or ":"
        if left is not None and right is not None:
            return f"{left:g}{separator}{right:g}"
    return None


def _reference_range(field: dict[str, Any]) -> dict[str, Any]:
    raw = field.get("raw")
    parsed = field.get("parsed")
    result = {"raw": raw, "min": None, "max": None, "operator": None}
    if not isinstance(parsed, dict):
        return result
    kind = parsed.get("kind")
    if kind == "interval":
        result["min"] = parsed.get("low")
        result["max"] = parsed.get("high")
    elif kind == "one_sided":
        operator = parsed.get("comparator")
        value = parsed.get("value")
        result["operator"] = operator
        if operator in {"<", "<="}:
            result["max"] = value
        elif operator in {">", ">="}:
            result["min"] = value
    return result


def _row_sort_key(row: dict[str, Any]) -> tuple[int, float, str]:
    page = int(row.get("page_number") or 1)
    metadata = row.get("merge_metadata") or {}
    y_value = metadata.get("row_y") or metadata.get("y") or metadata.get("min_y")
    if y_value is None:
        match = re.search(r"row-(\d+)", str(row.get("row_id") or ""))
        y_value = int(match.group(1)) if match else 0
    return page, float(y_value), str(row.get("row_id") or "")


def _is_medical_row(row: dict[str, Any]) -> bool:
    validation = row.get("validation") or {}
    status = validation.get("review_status")
    if status == "rejected":
        return False
    if validation.get("canonical_name") or validation.get("test_code"):
        return True
    return False


def map_pipeline_result_to_report(*, internal: dict[str, Any], original_filename: str) -> dict[str, Any]:
    rows = [row for row in (internal.get("rows") or []) if _is_medical_row(row)]
    rows = sorted(rows, key=_row_sort_key)
    tests = []
    for order, row in enumerate(rows, start=1):
        validation = row.get("validation") or {}
        result = validation.get("result") or {}
        unit = validation.get("unit") or {}
        reference_range = validation.get("reference_range") or {}
        flag = validation.get("flag") or {}
        review_status = validation.get("review_status")
        review_reasons = list(dict.fromkeys(validation.get("review_reasons") or validation.get("validation_warnings") or []))
        tests.append(
            {
                "order": order,
                "row_id": row.get("row_id"),
                "page": int(row.get("page_number") or 1),
                "test_code": validation.get("test_code"),
                "name": validation.get("canonical_name") or row.get("canonical_name"),
                "original_name": validation.get("raw_test_name") or row.get("test_name_raw") or (row.get("cells") or {}).get("test_name"),
                "value": _parsed_scalar(result),
                "value_raw": result.get("raw"),
                "unit": unit.get("normalized") or unit.get("raw"),
                "reference_range": _reference_range(reference_range),
                "flag": flag.get("normalized"),
                "needs_review": review_status in {"needs_review", "rejected"} or bool(review_reasons),
                "review_reasons": review_reasons,
            }
        )
    document_quality = internal.get("document_quality") or {}
    return {
        "status": internal.get("document_status") or "success",
        "document_type": "pdf" if (internal.get("document_type") or internal.get("input_type")) == "pdf" else "image",
        "original_filename": original_filename,
        "pages_count": int(internal.get("page_count") or len(internal.get("pages") or []) or 1),
        "tests_count": len(tests),
        "needs_review": bool(document_quality.get("review_required")) or any(test["needs_review"] for test in tests),
        "review_count": sum(1 for test in tests if test["needs_review"]),
        "tests": tests,
    }


def report_success_envelope(*, request_id: str, api_version: str, response_contract_version: str, profile_name: str, profile_version: str, report: dict[str, Any]) -> dict[str, Any]:
    return {
        "success": True,
        "request_id": request_id,
        "api_version": api_version,
        "response_contract_version": response_contract_version,
        "response_profile": {"name": profile_name, "version": profile_version},
        "report": report,
        "error": None,
    }
