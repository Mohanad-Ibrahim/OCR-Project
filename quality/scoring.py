from __future__ import annotations

import re
from statistics import mean, median
from typing import Any

from core.models import RawTableRow
from layout.text_direction import normalize_arabic_digits
from quality.config import DEFAULT_QUALITY_CONFIG, grade_from_score, severity_rank
from quality.reason_codes import reason, reason_codes


FIELD_WEIGHTS = {
    "test_name": 0.25,
    "result_value": 0.35,
    "unit": 0.15,
    "reference_range": 0.15,
    "flag": 0.10,
}


def clamp(value: Any, default: float | None = None) -> float | None:
    try:
        parsed = float(value)
    except (TypeError, ValueError):
        return default
    if parsed != parsed:
        return default
    return max(0.0, min(1.0, parsed))


def source_type_for_tokens(tokens: list[dict[str, Any]]) -> str | None:
    values = [token.get("source_type") for token in tokens if token.get("source_type")]
    if not values:
        return None
    unique = list(dict.fromkeys(values))
    return unique[0] if len(unique) == 1 else "mixed"


def aggregate_source_confidence(tokens: list[dict[str, Any]]) -> dict[str, Any]:
    source_type = source_type_for_tokens(tokens)
    values = [clamp(token.get("confidence")) for token in tokens if clamp(token.get("confidence")) is not None]
    values = [value for value in values if value is not None]
    if not tokens:
        return {
            "source": None,
            "availability": "missing_field",
            "method": "no_source_tokens",
            "aggregation": {"raw_min": None, "raw_mean": None, "raw_median": None, "token_count": 0, "calibrated_source": None},
            "reasons": [],
        }
    if not values and source_type == "pdf_native_text":
        return {
            "source": None,
            "availability": "source_not_applicable",
            "method": "native_pdf_no_ocr_source_confidence",
            "aggregation": {"raw_min": None, "raw_mean": None, "raw_median": None, "token_count": len(tokens), "calibrated_source": None},
            "reasons": [reason("native_pdf_no_ocr_confidence")],
        }
    if not values:
        return {
            "source": None,
            "availability": "missing",
            "method": "ocr_confidence_missing",
            "aggregation": {"raw_min": None, "raw_mean": None, "raw_median": None, "token_count": len(tokens), "calibrated_source": None},
            "reasons": [reason("source_confidence_missing")],
        }
    raw_min = min(values)
    raw_mean = mean(values)
    raw_median = median(values)
    calibrated = calibrate_source_value(raw_min)
    reasons = []
    if raw_min < DEFAULT_QUALITY_CONFIG.source_weak_threshold:
        reasons.append(reason("source_confidence_very_low", {"raw_min": round(raw_min, 4)}))
    elif raw_min < DEFAULT_QUALITY_CONFIG.source_moderate_threshold:
        reasons.append(reason("source_confidence_low", {"raw_min": round(raw_min, 4)}))
    return {
        "source": round(raw_min, 4),
        "availability": "available",
        "method": "minimum_source_token_confidence",
        "aggregation": {
            "raw_min": round(raw_min, 4),
            "raw_mean": round(raw_mean, 4),
            "raw_median": round(float(raw_median), 4),
            "token_count": len(tokens),
            "calibrated_source": calibrated,
        },
        "reasons": reasons,
    }


def calibrate_source_value(raw: float | None) -> float | None:
    raw = clamp(raw)
    if raw is None:
        return None
    config = DEFAULT_QUALITY_CONFIG
    if raw >= config.source_excellent_threshold:
        return round(0.99, 4)
    if raw >= config.source_strong_threshold:
        return round(0.94 + (raw - config.source_strong_threshold) * 0.8, 4)
    if raw >= config.source_moderate_threshold:
        return round(0.82 + (raw - config.source_moderate_threshold) * 1.5, 4)
    if raw >= config.source_weak_threshold:
        return round(0.62 + (raw - config.source_weak_threshold) * 1.3333, 4)
    return round(max(0.1, raw * 0.75), 4)


def normalize_rtl_comparator(raw: str | None, *, field_name: str, direction: str | None) -> dict[str, Any]:
    text = normalize_arabic_digits(str(raw or "").strip())
    if field_name not in {"reference_range", "result_value"} or direction not in {"rtl", "mixed"}:
        return {"raw": raw, "normalized": text, "changed": False, "warnings": []}
    if len(re.findall(r"[<>]", text)) != 1 or re.search(r"<=|>=", text):
        return {"raw": raw, "normalized": text, "changed": False, "warnings": []}
    match = re.fullmatch(r"([+-]?(?:\d+(?:[.,]\d+)?|\.\d+))\s*([<>])", text)
    if not match:
        return {"raw": raw, "normalized": text, "changed": False, "warnings": []}
    number, comparator = match.groups()
    reversed_comparator = "<" if comparator == ">" else ">"
    return {
        "raw": raw,
        "normalized": f"{reversed_comparator} {number}",
        "changed": True,
        "warnings": ["rtl_comparator_normalized"],
    }


def semantic_for_test_name(validation: dict[str, Any]) -> tuple[float, list[dict[str, Any]]]:
    status = validation.get("normalization_status")
    if not validation.get("raw_test_name"):
        return 0.05, [reason("missing_test_name")]
    if status == "exact":
        return 1.0, [reason("test_name_exact")]
    if status in {"alias_exact", "context_exact"}:
        return 0.96, [reason("test_name_alias_exact")]
    if status == "fuzzy_safe":
        return 0.72, [reason("test_name_fuzzy")]
    if status in {"unresolved", "rejected_non_result"}:
        return 0.15, [reason("test_name_unmatched")]
    return 0.75, []


def semantic_for_field(field_name: str, validation: dict[str, Any]) -> tuple[float, list[dict[str, Any]]]:
    if field_name == "test_name":
        return semantic_for_test_name(validation)
    key = {"result_value": "result", "reference_range": "reference_range", "unit": "unit", "flag": "flag"}[field_name]
    field = validation.get(key) or {}
    status = field.get("status")
    warnings = set(field.get("warnings") or [])
    reasons: list[dict[str, Any]] = []
    if field_name == "result_value":
        if status == "missing":
            return 0.0, [reason("missing_result")]
        if "unparseable_result" in warnings or status in {"invalid", "ambiguous"}:
            return 0.18, [reason("result_unparseable")]
        return 1.0, [reason("result_valid")]
    if field_name == "unit":
        if status == "missing":
            return 0.55, [reason("missing_unit")]
        if "unknown_unit" in warnings or status == "unknown_plausible":
            return 0.62, [reason("unit_unknown")]
        if status in {"invalid", "invalid_or_misaligned"}:
            return 0.25, [reason("unit_unknown")]
        return 0.95, [reason("unit_valid")]
    if field_name == "reference_range":
        if status == "missing":
            return 0.82, [reason("missing_reference_range")]
        if "malformed_reference_range" in warnings or status == "invalid":
            return 0.40, [reason("reference_range_unparseable")]
        reasons = [reason("reference_range_valid")]
        if "rtl_comparator_normalized" in warnings:
            reasons.append(reason("rtl_comparator_normalized"))
        return 0.95, reasons
    if field_name == "flag":
        if status == "missing":
            return 1.0, []
        if status == "needs_review":
            return 0.72, [reason("flag_unknown")]
        return 0.95, []
    return 0.75, reasons


def structural_confidence(row: RawTableRow, field_name: str) -> tuple[float, list[dict[str, Any]]]:
    metadata = row.merge_metadata or {}
    reasons: list[dict[str, Any]] = []
    score = 0.96
    alignment_warnings = set(metadata.get("alignment_warnings") or [])
    if alignment_warnings:
        score = min(score, 0.72)
        reasons.append(reason("row_alignment_warning", {"warnings": sorted(alignment_warnings)}))
    if metadata.get("was_merged") and metadata.get("merge_confidence") is not None and float(metadata.get("merge_confidence") or 0) < 0.7:
        score = min(score, 0.62)
        reasons.append(reason("row_merge_low_confidence"))
    ambiguous = [
        item for item in metadata.get("ambiguous_field_evidence") or []
        if item.get("field") == field_name
    ]
    if ambiguous:
        score = min(score, 0.38)
        reasons.append(reason("field_assignment_ambiguous", {"count": len(ambiguous)}))
    multi_row = [
        item for item in metadata.get("multi_row_evidence") or []
        if item.get("original_assigned_field") == field_name or item.get("field") == field_name
    ]
    if multi_row:
        score = min(score, 0.42)
        reasons.append(reason("token_spans_multiple_rows", {"count": len(multi_row)}))
    if not row.cells.get("test_name") and field_name == "test_name":
        score = min(score, 0.15)
        reasons.append(reason("missing_test_name"))
    return round(score, 4), reasons


def field_confidence(row: RawTableRow, field_name: str) -> dict[str, Any]:
    tokens = list((row.cell_tokens or {}).get(field_name) or [])
    validation = row.validation_metadata or {}
    source = aggregate_source_confidence(tokens)
    structural_score, structural_reasons = structural_confidence(row, field_name)
    semantic_score, semantic_reasons = semantic_for_field(field_name, validation)
    reasons = source["reasons"] + structural_reasons + semantic_reasons
    source_component = source["aggregation"]["calibrated_source"]
    if source["availability"] == "source_not_applicable":
        calibrated = structural_score * 0.55 + semantic_score * 0.45
        method = "native_text_structural_semantic"
    elif source_component is None:
        calibrated = structural_score * 0.50 + semantic_score * 0.50
        method = "source_missing_structural_semantic"
    else:
        calibrated = source_component * 0.45 + structural_score * 0.30 + semantic_score * 0.25
        method = "ocr_min_token_plus_structural_semantic"
    return {
        "source": source["source"],
        "structural": round(structural_score, 4),
        "semantic": round(semantic_score, 4),
        "calibrated": round(max(0.0, min(1.0, calibrated)), 4),
        "availability": source["availability"],
        "method": method,
        "aggregation": source["aggregation"],
        "reasons": dedupe_reasons(reasons),
    }


def dedupe_reasons(reasons: list[dict[str, Any]]) -> list[dict[str, Any]]:
    seen = set()
    result = []
    for item in reasons:
        code = item.get("code")
        if code in seen:
            continue
        seen.add(code)
        result.append(item)
    return result


def highest_severity(reasons: list[dict[str, Any]]) -> str:
    if not reasons:
        return "info"
    return max((str(item.get("severity") or "info") for item in reasons), key=severity_rank)


def review_priority(score: float, reasons: list[dict[str, Any]]) -> int:
    base_by_severity = {"info": 0, "low": 12, "medium": 35, "high": 70, "critical": 92}
    severity = highest_severity(reasons)
    priority = base_by_severity[severity] + int(round((1.0 - score) * 25))
    codes = set(reason_codes(reasons))
    if "missing_result" in codes:
        priority = max(priority, 80)
    if "source_confidence_very_low" in codes:
        priority = max(priority, 72)
    if "field_assignment_ambiguous" in codes:
        priority = max(priority, 78)
    return max(0, min(100, priority))


def recommended_review_status(score: float, reasons: list[dict[str, Any]], existing_status: str | None) -> str:
    severity = highest_severity(reasons)
    if existing_status == "rejected" or severity == "critical" or score < 0.30:
        return "rejected"
    if existing_status == "needs_review" or severity in {"medium", "high"} or score < 0.75:
        return "needs_review"
    if reasons and any(item.get("severity") in {"info", "low"} for item in reasons):
        return "accepted_with_notes"
    return "accepted"


def build_row_quality(row: RawTableRow) -> dict[str, Any]:
    validation = row.validation_metadata or {}
    field_confidences = {field_name: field_confidence(row, field_name) for field_name in FIELD_WEIGHTS}
    score = sum(field_confidences[field]["calibrated"] * weight for field, weight in FIELD_WEIGHTS.items())
    all_reasons = dedupe_reasons([reason for field in field_confidences.values() for reason in field["reasons"]])
    if validation.get("review_status") == "rejected":
        score = min(score, 0.20)
    if validation.get("review_status") == "needs_review":
        score = min(score, 0.74)
    if "missing_result" in reason_codes(all_reasons):
        score = min(score, 0.45)
    if "field_assignment_ambiguous" in reason_codes(all_reasons):
        score = min(score, 0.50)
    if "test_name_fuzzy" in reason_codes(all_reasons):
        score = min(score, 0.74)
    score = round(max(0.0, min(1.0, score)), 4)
    priority = review_priority(score, all_reasons)
    return {
        "score": score,
        "grade": grade_from_score(score),
        "review_required": priority >= 25 or validation.get("review_status") in {"needs_review", "rejected"},
        "review_priority": priority,
        "highest_severity": highest_severity(all_reasons),
        "recommended_review_status": recommended_review_status(score, all_reasons, validation.get("review_status")),
        "reasons": all_reasons,
        "field_confidence": field_confidences,
    }


def annotate_rows_with_quality(rows: list[RawTableRow]) -> list[RawTableRow]:
    for row in rows:
        validation = dict(row.validation_metadata or {})
        row_quality = build_row_quality(row)
        validation["field_confidence"] = row_quality["field_confidence"]
        validation["row_quality"] = {key: value for key, value in row_quality.items() if key != "field_confidence"}
        for field_name, quality in row_quality["field_confidence"].items():
            validation_key = {"result_value": "result", "test_name": None, "reference_range": "reference_range", "unit": "unit", "flag": "flag"}[field_name]
            if validation_key and isinstance(validation.get(validation_key), dict):
                validation[validation_key] = {**validation[validation_key], "confidence_detail": quality}
        row.validation_metadata = validation
    return rows


def summarize_row_counts(rows: list[dict[str, Any]]) -> dict[str, int]:
    counts = {"accepted_rows": 0, "review_rows": 0, "rejected_rows": 0}
    for row in rows:
        status = ((row.get("validation") or {}).get("row_quality") or {}).get("recommended_review_status") or (row.get("validation") or {}).get("review_status")
        if status == "rejected":
            counts["rejected_rows"] += 1
        elif status == "needs_review":
            counts["review_rows"] += 1
        else:
            counts["accepted_rows"] += 1
    return counts


def build_page_quality(page: dict[str, Any]) -> dict[str, Any]:
    rows = page.get("rows") or []
    status = page.get("status")
    reasons: list[dict[str, Any]] = []
    row_count = len(rows)
    counts = summarize_row_counts(rows)
    if status == "failed":
        reasons.append(reason("page_failed"))
        score = 0.0
        state = "failed"
    elif status == "skipped_empty":
        reasons.append(reason("page_empty"))
        score = 1.0
        state = "not_applicable"
    else:
        state = "partial" if status == "partial" else "usable"
        row_scores = [((row.get("validation") or {}).get("row_quality") or {}).get("score", 0.5) for row in rows]
        score = mean(row_scores) if row_scores else 0.45
        if status == "partial":
            reasons.append(reason("page_partial"))
            score = min(score, 0.74)
        if row_count == 0:
            reasons.append(reason("low_row_count"))
            score = min(score, 0.45)
        review_ratio = counts["review_rows"] / max(row_count, 1)
        if review_ratio >= DEFAULT_QUALITY_CONFIG.page_high_review_ratio:
            reasons.append(reason("high_review_row_ratio", {"review_ratio": round(review_ratio, 4)}))
            score = min(score, 0.68)
        row_reasons = [
            item
            for row in rows
            for item in (((row.get("validation") or {}).get("row_quality") or {}).get("reasons") or [])
            if item.get("severity") in {"high", "critical"}
        ]
        reasons.extend(row_reasons)
    score = round(max(0.0, min(1.0, score)), 4)
    reasons = dedupe_reasons(reasons)
    priority = review_priority(score, reasons)
    review_ratio = counts["review_rows"] / max(row_count, 1)
    return {
        "score": score,
        "grade": grade_from_score(score) if state != "not_applicable" else "not_applicable",
        "state": state,
        "review_required": priority >= 25,
        "review_priority": priority,
        "highest_severity": highest_severity(reasons),
        "row_count": row_count,
        **counts,
        "review_ratio": round(review_ratio, 4),
        "reasons": reasons,
    }


def build_document_quality(result: dict[str, Any]) -> dict[str, Any]:
    rows = result.get("rows") or []
    pages = result.get("pages") or []
    reasons: list[dict[str, Any]] = []
    counts = summarize_row_counts(rows)
    total_rows = len(rows)
    if result.get("document_status") == "partial":
        reasons.append(reason("document_partial"))
    failed_pages = int(result.get("failed_page_count") or 0)
    if failed_pages:
        reasons.append(reason("document_has_failed_pages", {"failed_page_count": failed_pages}))
    if total_rows == 0:
        reasons.append(reason("document_has_no_rows"))
    source_types = {row.get("source_type") for row in rows if row.get("source_type")}
    if len(source_types) > 1:
        reasons.append(reason("mixed_page_sources", {"source_types": sorted(source_types)}))
    row_scores = [((row.get("validation") or {}).get("row_quality") or {}).get("score", 0.5) for row in rows]
    usable_pages = [page for page in pages if (page.get("page_quality") or {}).get("state") in {"usable", "partial"}]
    page_scores = [(page.get("page_quality") or {}).get("score", 0.5) for page in usable_pages]
    score = 0.0 if not total_rows else (mean(row_scores) * 0.70 + (mean(page_scores) if page_scores else 0.8) * 0.30)
    review_ratio = counts["review_rows"] / max(total_rows, 1)
    if review_ratio >= DEFAULT_QUALITY_CONFIG.document_high_review_ratio:
        reasons.append(reason("high_review_row_ratio", {"review_ratio": round(review_ratio, 4)}))
        score = min(score, 0.68)
    if failed_pages:
        score = min(score, 0.54 if total_rows else 0.20)
    if total_rows == 0:
        score = 0.0
    high_row_reasons = [
        item
        for row in rows
        for item in (((row.get("validation") or {}).get("row_quality") or {}).get("reasons") or [])
        if item.get("severity") in {"high", "critical"}
    ]
    reasons.extend(high_row_reasons)
    reasons = dedupe_reasons(reasons)
    score = round(max(0.0, min(1.0, score)), 4)
    priority = review_priority(score, reasons)
    return {
        "score": score,
        "grade": grade_from_score(score),
        "status": result.get("document_status") or "success",
        "review_required": priority >= 25 or bool(reasons),
        "review_priority": priority,
        "highest_severity": highest_severity(reasons),
        "page_count": result.get("page_count") or (len(pages) if pages else 1),
        "usable_page_count": len(usable_pages) if pages else (1 if total_rows else 0),
        "failed_page_count": failed_pages,
        "total_rows": total_rows,
        **counts,
        "review_ratio": round(review_ratio, 4),
        "reasons": reasons or ([reason("document_requires_review")] if counts["review_rows"] else []),
    }
