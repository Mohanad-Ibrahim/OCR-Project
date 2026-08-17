from __future__ import annotations

from typing import Any

from api.response_profiles import ResponseProfile
from quality.reason_codes import reason_codes


def _quality_summary(quality: dict[str, Any] | None) -> dict[str, Any]:
    quality = quality or {}
    return {
        "score": quality.get("score"),
        "grade": quality.get("grade"),
        "review_required": bool(quality.get("review_required")),
        "review_priority": quality.get("review_priority"),
        "reason_codes": reason_codes(quality.get("reasons") or []),
    }


def _safe_parsed_value(parsed: Any) -> Any:
    if isinstance(parsed, dict) and "value" in parsed and len(parsed) <= 3:
        return parsed.get("value")
    return parsed


def _map_test(row: dict[str, Any]) -> dict[str, Any]:
    validation = row.get("validation") or {}
    result = validation.get("result") or {}
    unit = validation.get("unit") or {}
    reference_range = validation.get("reference_range") or {}
    return {
        "row_id": row.get("row_id"),
        "page_number": row.get("page_number") or 1,
        "source_type": row.get("source_type"),
        "original_test_name": validation.get("raw_test_name") or row.get("test_name_raw") or (row.get("cells") or {}).get("test_name"),
        "canonical_name": validation.get("canonical_name") or row.get("canonical_name"),
        "test_code": validation.get("test_code"),
        "kbs_test_id": validation.get("kbs_test_id"),
        "value": {
            "raw": result.get("raw"),
            "normalized": result.get("normalized_text"),
            "parsed": _safe_parsed_value(result.get("parsed")),
        },
        "unit": {
            "raw": unit.get("raw"),
            "normalized": unit.get("normalized"),
        },
        "reference_range": {
            "raw": reference_range.get("raw"),
            "normalized": reference_range.get("normalized_text"),
            "parsed": reference_range.get("parsed"),
        },
        "flag": (validation.get("flag") or {}).get("normalized"),
        "confidence": validation.get("field_confidence") or row.get("field_confidence") or {},
        "quality": validation.get("row_quality") or row.get("row_quality") or {},
        "review_status": validation.get("review_status"),
        "warnings": validation.get("validation_warnings") or [],
        "review_reasons": validation.get("review_reasons") or validation.get("validation_warnings") or [],
    }


def _map_pages(internal: dict[str, Any]) -> list[dict[str, Any]]:
    pages = internal.get("pages") or []
    if pages:
        return [
            {
                "page_number": int(page.get("page_number") or 1),
                "status": page.get("status") or "success",
                "classification": page.get("classification") or "unknown",
                "source_type": page.get("extraction_strategy"),
                "row_count": int(page.get("row_count") or len(page.get("rows") or [])),
                "quality": page.get("page_quality") or {},
                "warnings": page.get("warnings") or [],
                "error": (page.get("errors") or [None])[0],
                "errors": page.get("errors") or [],
            }
            for page in pages
        ]
    return [
        {
            "page_number": 1,
            "status": internal.get("document_status") or "success",
            "classification": "image",
            "source_type": "ocr_image",
            "row_count": len(internal.get("rows") or []),
            "quality": {},
            "warnings": [],
            "error": None,
            "errors": [],
        }
    ]


def map_pipeline_result_to_public(
    *,
    internal: dict[str, Any],
    original_filename: str,
    language: str,
    include_diagnostics: bool = False,
) -> dict[str, Any]:
    input_type = internal.get("document_type") or internal.get("input_type") or "image"
    document_type = "pdf" if input_type == "pdf" else "image"
    pages = _map_pages(internal)
    document_quality = internal.get("document_quality") or {}
    data = {
        "document": {
            "document_type": document_type,
            "original_filename": original_filename,
            "status": internal.get("document_status") or "success",
            "classification": internal.get("classification") or document_type,
            "language": language,
            "page_count": int(internal.get("page_count") or len(pages) or 1),
        },
        "quality": _quality_summary(document_quality),
        "pages": pages,
        "tests": [_map_test(row) for row in internal.get("rows") or []],
        "review_queue": internal.get("review_queue") or [],
        "warnings": [],
    }
    if include_diagnostics:
        data["diagnostics"] = {
            "validation_summary": internal.get("validation_summary"),
            "text_direction_summary": internal.get("text_direction_summary"),
            "pdf_diagnostics": internal.get("pdf_diagnostics"),
        }
    return data


def _project_object(item: dict[str, Any], fields: tuple[str, ...], aliases: dict[str, str] | None = None) -> dict[str, Any]:
    aliases = aliases or {}
    return {aliases.get(field, field): item.get(field) for field in fields if field in item}


def _drop_empty(value: Any, *, omit_nulls: bool, omit_empty_lists: bool, omit_empty_objects: bool, preserve_keys: set[str] | None = None) -> Any:
    preserve_keys = preserve_keys or set()
    if isinstance(value, dict):
        result = {}
        for key, item in value.items():
            cleaned = _drop_empty(
                item,
                omit_nulls=omit_nulls,
                omit_empty_lists=omit_empty_lists,
                omit_empty_objects=omit_empty_objects,
                preserve_keys=preserve_keys,
            )
            if key not in preserve_keys and omit_nulls and cleaned is None:
                continue
            if key not in preserve_keys and omit_empty_lists and cleaned == []:
                continue
            if key not in preserve_keys and omit_empty_objects and cleaned == {}:
                continue
            result[key] = cleaned
        return result
    if isinstance(value, list):
        return [
            _drop_empty(
                item,
                omit_nulls=omit_nulls,
                omit_empty_lists=omit_empty_lists,
                omit_empty_objects=omit_empty_objects,
                preserve_keys=preserve_keys,
            )
            for item in value
        ]
    return value


def _can_flatten_single_page(data: dict[str, Any]) -> bool:
    document = data.get("document") or {}
    pages = data.get("pages") or []
    if int(document.get("page_count") or 1) != 1:
        return False
    if document.get("status") not in {"success", None}:
        return False
    if len(pages) > 1:
        return False
    if pages and (pages[0].get("errors") or []):
        return False
    return True


def apply_response_profile(envelope: dict[str, Any], profile: ResponseProfile, *, include_diagnostics: bool) -> dict[str, Any]:
    projected = {
        "success": envelope.get("success"),
        "request_id": envelope.get("request_id"),
        "api_version": envelope.get("api_version"),
        "response_contract_version": envelope.get("response_contract_version"),
        "response_profile": {"name": profile.name, "version": profile.version},
        "data": None,
        "error": envelope.get("error"),
    }
    data = envelope.get("data")
    if data is None:
        return projected

    projected_data: dict[str, Any] = {}
    for section, enabled in profile.include.items():
        if not enabled or section not in data:
            continue
        if section == "tests":
            projected_data["tests"] = [
                _project_object(test, profile.test_fields, profile.field_aliases)
                for test in data.get("tests") or []
            ]
        elif section == "pages":
            projected_data["pages"] = [
                _project_object(page, profile.page_fields)
                for page in data.get("pages") or []
            ]
        elif section == "diagnostics":
            if include_diagnostics and profile.include.get("diagnostics"):
                projected_data["diagnostics"] = data.get("diagnostics")
        else:
            projected_data[section] = data.get(section)

    if profile.flatten_single_page and _can_flatten_single_page(data):
        projected_data.pop("pages", None)

    projected["data"] = _drop_empty(
        projected_data,
        omit_nulls=profile.omit_null_fields,
        omit_empty_lists=profile.omit_empty_lists,
        omit_empty_objects=profile.omit_empty_objects,
        preserve_keys={"success", "request_id", "api_version", "response_contract_version", "data", "error"},
    )
    return projected
