import re
from typing import Any

from layout.text_direction import contains_arabic, normalize_arabic_digits, normalize_for_matching
from postprocessing.normalizers import normalize_unit
from quality.scoring import normalize_rtl_comparator


CONFIDENCE_THRESHOLDS = {
    "high": 0.90,
    "medium": 0.70,
    "low": 0.45,
}

TEXT_RESULT_VALUES = {
    "negative": "Negative",
    "positive": "Positive",
    "reactive": "Reactive",
    "non reactive": "Non-Reactive",
    "non-reactive": "Non-Reactive",
    "detected": "Detected",
    "not detected": "Not Detected",
    "trace": "Trace",
    "normal": "Normal",
    "abnormal": "Abnormal",
    "سلبي": "Negative",
    "ايجابي": "Positive",
    "طبيعي": "Normal",
    "غير طبيعي": "Abnormal",
}

TEXT_RANGE_VALUES = {
    "negative": "Negative",
    "non reactive": "Non-Reactive",
    "non-reactive": "Non-Reactive",
    "not detected": "Not Detected",
    "normal": "Normal",
    "سلبي": "Negative",
    "طبيعي": "Normal",
}

RECOGNIZED_EXTRA_UNITS = {
    "/cu mm",
    "cell/cumm",
    "cells/cumm",
    "x1000/cumm",
    "10^6/ul",
    "mill/cmm",
    "lacs/cumm",
    "vol%",
    "iu/l",
    "ng/ml",
    "mmol/l",
    "ملغ/دل",
    "مغ/دل",
    "غ/دل",
    "ميكرولتر",
}


def is_field_punctuation_only(text: str | None) -> bool:
    value = str(text or "").strip()
    return not value or not re.search(r"[A-Za-z0-9٠-٩۰-۹\u0600-\u06FF]", value)


def normalize_field_text(text: str | None) -> str | None:
    if text is None:
        return None
    value = re.sub(r"\s+", " ", str(text).strip())
    return value if value else None


def normalized_parse_text(text: str | None) -> str:
    value = normalize_arabic_digits(str(text or "")).strip()
    return value.replace("≤", "<=").replace("≥", ">=")


def confidence_band(confidence: float | None) -> str:
    if confidence is None:
        return "missing"
    if confidence >= CONFIDENCE_THRESHOLDS["high"]:
        return "high"
    if confidence >= CONFIDENCE_THRESHOLDS["medium"]:
        return "medium"
    if confidence >= CONFIDENCE_THRESHOLDS["low"]:
        return "low"
    return "critical"


def field_confidence(tokens: list[dict[str, Any]] | None) -> float | None:
    values = [item.get("confidence") for item in (tokens or []) if item.get("confidence") is not None]
    if not values:
        return None
    return round(min(float(value) for value in values), 4)


def field_confidences(cell_tokens: dict[str, list[dict[str, Any]]]) -> dict[str, float | None]:
    return {
        "test_name": field_confidence(cell_tokens.get("test_name")),
        "result_value": field_confidence(cell_tokens.get("result_value")),
        "unit": field_confidence(cell_tokens.get("unit")),
        "reference_range": field_confidence(cell_tokens.get("reference_range")),
        "flag": field_confidence(cell_tokens.get("flag")),
    }


def apply_confidence_status(
    status: str,
    confidence: float | None,
    warnings: list[str],
    *,
    low_code: str,
    critical_code: str | None = None,
) -> str:
    band = confidence_band(confidence)
    if band == "critical":
        warnings.append(critical_code or low_code)
        return "needs_review"
    if band == "low":
        warnings.append(low_code)
        return "needs_review"
    return status


def append_result_confidence_warning(confidence: float | None, warnings: list[str]) -> None:
    band = confidence_band(confidence)
    if band == "critical":
        warnings.append("critically_low_result_confidence")
    elif band == "low":
        warnings.append("low_result_confidence")


def ordered_unique_warnings(warnings: list[str]) -> list[str]:
    return list(dict.fromkeys(warnings))


def parse_number_token(text: str) -> tuple[float | None, list[str]]:
    warnings: list[str] = []
    value = normalized_parse_text(text)

    if value.startswith(".") or value.startswith("-.") or value.startswith("+."):
        warnings.append("ambiguous_leading_decimal")
        value = value.replace("+.", "+0.", 1).replace("-.", "-0.", 1)
        if value.startswith("."):
            value = "0" + value

    if "," in value and "." not in value and re.fullmatch(r"[+-]?\d{1,3}(,\d{3})+", value):
        value = value.replace(",", "")
    elif "," in value:
        value = value.replace(",", ".")

    if not re.fullmatch(r"[+-]?\d+(\.\d+)?", value):
        return None, warnings

    return float(value), warnings


def parse_result_value(raw: str | None, confidence: float | None = None, direction: str | None = None) -> dict[str, Any]:
    text = normalize_field_text(raw)
    warnings: list[str] = []

    if text is None:
        return {
            "raw": raw,
            "normalized_text": None,
            "parsed": None,
            "status": "missing",
            "confidence": confidence,
            "warnings": ["missing_result"],
        }

    rtl_comparator = normalize_rtl_comparator(text, field_name="result_value", direction=direction)
    if rtl_comparator["changed"]:
        text_for_parse = rtl_comparator["normalized"]
        warnings.extend(rtl_comparator["warnings"])
    else:
        text_for_parse = text

    normalized_text = normalized_parse_text(text_for_parse)
    lowered = normalize_for_matching(text)
    if lowered in TEXT_RESULT_VALUES:
        status = apply_confidence_status("valid_text", confidence, warnings, low_code="low_result_confidence", critical_code="critically_low_result_confidence")
        return {
            "raw": raw,
            "normalized_text": TEXT_RESULT_VALUES[lowered],
            "parsed": {"kind": "text", "value": TEXT_RESULT_VALUES[lowered]},
            "status": status,
            "confidence": confidence,
            "warnings": warnings,
        }

    comparator_match = re.fullmatch(r"(<=|>=|<|>)\s*([+-]?(?:\d+(?:[.,]\d+)?|\.\d+))", normalized_text)
    if comparator_match:
        value, number_warnings = parse_number_token(comparator_match.group(2))
        warnings.extend(number_warnings)
        status = "valid_comparator" if not number_warnings else "needs_review"
        status = apply_confidence_status(status, confidence, warnings, low_code="low_result_confidence", critical_code="critically_low_result_confidence")
        return {
            "raw": raw,
            "normalized_text": f"{comparator_match.group(1)}{normalize_arabic_digits(comparator_match.group(2))}",
            "parsed": {"kind": "numeric", "value": value, "comparator": comparator_match.group(1)},
            "status": status,
            "confidence": confidence,
            "warnings": warnings,
        }

    if re.fullmatch(r"\d+\s*[:/]\s*\d+", normalized_text):
        separator = ":" if ":" in normalized_text else "/"
        left, right = re.split(r"\s*[:/]\s*", normalized_text)
        return {
            "raw": raw,
            "normalized_text": f"{left}{separator}{right}",
            "parsed": {"kind": "ratio", "left": float(left), "right": float(right), "separator": separator},
            "status": apply_confidence_status("valid", confidence, warnings, low_code="low_result_confidence", critical_code="critically_low_result_confidence"),
            "confidence": confidence,
            "warnings": warnings,
        }

    value, number_warnings = parse_number_token(normalized_text)
    if value is not None:
        warnings.extend(number_warnings)
        status = "valid" if not number_warnings else "needs_review"
        status = apply_confidence_status(status, confidence, warnings, low_code="low_result_confidence", critical_code="critically_low_result_confidence")
        return {
            "raw": raw,
            "normalized_text": normalized_text,
            "parsed": {"kind": "numeric", "value": value},
            "status": status,
            "confidence": confidence,
            "warnings": warnings,
        }

    if re.search(r"[A-Za-z\u0600-\u06FF]", text):
        warnings.append("unparseable_result")
        append_result_confidence_warning(confidence, warnings)
        return {
            "raw": raw,
            "normalized_text": text,
            "parsed": None,
            "status": "invalid",
            "confidence": confidence,
            "warnings": ordered_unique_warnings(warnings),
        }

    warnings.append("ambiguous_result")
    append_result_confidence_warning(confidence, warnings)
    return {
        "raw": raw,
        "normalized_text": text,
        "parsed": None,
        "status": "ambiguous",
        "confidence": confidence,
        "warnings": ordered_unique_warnings(warnings),
    }


def normalize_range_text(text: str) -> str:
    text = normalize_arabic_digits(text)
    text = text.replace("≤", "<=").replace("≥", ">=")
    text = text.replace("–", "-").replace("—", "-").replace("â€“", "-").replace("â€”", "-")
    text = re.sub(r"\bto\b", "-", text, flags=re.IGNORECASE)
    text = re.sub(r"\b(?:من)\s+([+-]?(?:\d+(?:[.,]\d+)?|\.\d+))\s+(?:إلى|الى)\s+([+-]?(?:\d+(?:[.,]\d+)?|\.\d+))\b", r"\1 - \2", text)
    text = re.sub(r"\b(?:إلى|الى)\b", "-", text)
    text = re.sub(r"\s*-\s*", " - ", text)
    return re.sub(r"\s+", " ", text).strip()


def parse_reference_range(raw: str | None, confidence: float | None = None, direction: str | None = None) -> dict[str, Any]:
    text = normalize_field_text(raw)
    warnings: list[str] = []

    if text is None:
        return {
            "raw": raw,
            "normalized_text": None,
            "parsed": None,
            "status": "missing",
            "confidence": confidence,
            "warnings": [],
        }

    if is_field_punctuation_only(text):
        return {
            "raw": raw,
            "normalized_text": text,
            "parsed": None,
            "status": "invalid",
            "confidence": confidence,
            "warnings": ["malformed_reference_range"],
        }

    lowered = normalize_for_matching(text)
    if any(label in lowered for label in ["male:", "female:", "adult:", "child:"]):
        return {
            "raw": raw,
            "normalized_text": text,
            "parsed": {"kind": "textual_or_conditional", "value": text},
            "status": "needs_review",
            "confidence": confidence,
            "warnings": [],
        }

    if lowered in TEXT_RANGE_VALUES:
        return {
            "raw": raw,
            "normalized_text": TEXT_RANGE_VALUES[lowered],
            "parsed": {"kind": "text", "value": TEXT_RANGE_VALUES[lowered]},
            "status": apply_confidence_status("valid_text", confidence, warnings, low_code="low_reference_range_confidence"),
            "confidence": confidence,
            "warnings": warnings,
        }

    rtl_comparator = normalize_rtl_comparator(text, field_name="reference_range", direction=direction)
    text_for_parse = rtl_comparator["normalized"] if rtl_comparator["changed"] else text
    if rtl_comparator["changed"]:
        warnings.extend(rtl_comparator["warnings"])

    normalized = normalize_range_text(text_for_parse)
    if re.search(r"\d+\.\d+\.\d+", normalized) or "--" in text:
        return {
            "raw": raw,
            "normalized_text": normalized,
            "parsed": None,
            "status": "invalid",
            "confidence": confidence,
            "warnings": ordered_unique_warnings(warnings + ["malformed_reference_range"]),
        }

    one_sided = re.fullmatch(r"(<=|>=|<|>)\s*([+-]?(?:\d+(?:[.,]\d+)?|\.\d+))", normalized)
    word_one_sided = re.fullmatch(r"(up to|less than|more than|اقل من|اكبر من|حتى)\s+([+-]?(?:\d+(?:[.,]\d+)?|\.\d+))", lowered)
    if one_sided or word_one_sided:
        comparator = one_sided.group(1) if one_sided else {
            "up to": "<=",
            "less than": "<",
            "more than": ">",
            "اقل من": "<",
            "اكبر من": ">",
            "حتى": "<=",
        }[word_one_sided.group(1)]
        number = one_sided.group(2) if one_sided else word_one_sided.group(2)
        value, number_warnings = parse_number_token(number)
        warnings.extend(number_warnings)
        status = "valid_comparator" if not number_warnings else "needs_review"
        status = apply_confidence_status(status, confidence, warnings, low_code="low_reference_range_confidence")
        return {
            "raw": raw,
            "normalized_text": normalized,
            "parsed": {"kind": "one_sided", "value": value, "comparator": comparator},
            "status": status,
            "confidence": confidence,
            "warnings": ordered_unique_warnings(warnings),
        }

    interval = re.fullmatch(r"([+-]?(?:\d+(?:[.,]\d+)?|\.\d+))\s*-\s*([+-]?(?:\d+(?:[.,]\d+)?|\.\d+))", normalized)
    if interval:
        low, low_warnings = parse_number_token(interval.group(1))
        high, high_warnings = parse_number_token(interval.group(2))
        warnings.extend(low_warnings)
        warnings.extend(high_warnings)
        status = "valid"
        if warnings:
            status = "needs_review"
        if low is not None and high is not None and low > high:
            warnings.append("reversed_reference_range")
            status = "needs_review"
        status = apply_confidence_status(status, confidence, warnings, low_code="low_reference_range_confidence")
        return {
            "raw": raw,
            "normalized_text": normalized,
            "parsed": {
                "kind": "interval",
                "low": low,
                "high": high,
                "low_inclusive": True,
                "high_inclusive": True,
            },
            "status": status,
            "confidence": confidence,
            "warnings": ordered_unique_warnings(warnings),
        }

    return {
        "raw": raw,
        "normalized_text": normalized,
        "parsed": None,
        "status": "invalid",
        "confidence": confidence,
        "warnings": ["malformed_reference_range"],
    }


def validate_unit(raw: str | None, confidence: float | None = None) -> dict[str, Any]:
    text = normalize_field_text(raw)
    warnings: list[str] = []

    if text is None:
        return {
            "raw": raw,
            "normalized": None,
            "status": "missing",
            "confidence": confidence,
            "warnings": ["missing_unit"],
        }

    normalized_text = normalized_parse_text(text)
    if re.fullmatch(r"\d+(\.\d+)?", normalized_text):
        return {
            "raw": raw,
            "normalized": normalized_text,
            "status": "invalid_or_misaligned",
            "confidence": confidence,
            "warnings": ["numeric_only_unit", "field_alignment_suspected"],
        }

    if is_field_punctuation_only(text):
        return {
            "raw": raw,
            "normalized": text,
            "status": "invalid",
            "confidence": confidence,
            "warnings": ["malformed_unit"],
        }

    normalized, unit_meta = normalize_unit(text)
    if normalized != text or unit_meta.get("score", 0) >= 0.75:
        status = apply_confidence_status("valid", confidence, warnings, low_code="low_unit_confidence")
        return {
            "raw": raw,
            "normalized": normalized,
            "status": status,
            "confidence": confidence,
            "warnings": warnings,
        }

    lowered = normalize_for_matching(text)
    if (
        lowered in RECOGNIZED_EXTRA_UNITS
        or (contains_arabic(text) and len(text) <= 24)
        or re.fullmatch(r"[A-Za-z%/^\d.\-\s]+", text) and re.search(r"[A-Za-z%]", text) and len(text) <= 24
    ):
        warnings.append("unknown_unit")
        status = apply_confidence_status("unknown_plausible", confidence, warnings, low_code="low_unit_confidence")
        return {
            "raw": raw,
            "normalized": text,
            "status": status,
            "confidence": confidence,
            "warnings": warnings,
        }

    return {
        "raw": raw,
        "normalized": text,
        "status": "invalid",
        "confidence": confidence,
        "warnings": ["malformed_unit"],
    }


def validate_flag(raw: str | None, confidence: float | None = None) -> dict[str, Any]:
    text = normalize_field_text(raw)
    if text is None:
        return {"raw": raw, "normalized": None, "status": "missing", "confidence": confidence, "warnings": []}
    flag_map = {
        "H": "H",
        "L": "L",
        "Normal": "Normal",
        "مرتفع": "high",
        "منخفض": "low",
        "طبيعي": "normal",
        "حرج": "critical",
        "موجب": "positive",
        "إيجابي": "positive",
        "ايجابي": "positive",
        "سالب": "negative",
        "سلبي": "negative",
    }
    key = text if text in flag_map else normalize_for_matching(text)
    normalized = flag_map.get(key)
    status = "valid" if normalized is not None else "needs_review"
    return {"raw": raw, "normalized": normalized or text, "status": status, "confidence": confidence, "warnings": [] if status == "valid" else ["field_alignment_suspected"]}


def validate_row_fields(
    *,
    original_cells: dict[str, str | None],
    normalized_cells: dict[str, str | None],
    cell_tokens: dict[str, list[dict[str, Any]]],
    test_meta: dict[str, Any],
    row_role: str,
    rejected: bool,
    merge_metadata: dict[str, Any] | None = None,
) -> dict[str, Any]:
    confidences = field_confidences(cell_tokens)
    text_direction = (merge_metadata or {}).get("text_direction") or {}
    direction = text_direction.get("direction") or text_direction.get("line_direction")
    result = parse_result_value(original_cells.get("result_value"), confidences.get("result_value"), direction=direction)
    reference = parse_reference_range(original_cells.get("reference_range"), confidences.get("reference_range"), direction=direction)
    unit = validate_unit(original_cells.get("unit"), confidences.get("unit"))
    flag = validate_flag(original_cells.get("flag"), confidences.get("flag"))

    warnings = []
    fields = {
        "result": result,
        "reference_range": reference,
        "unit": unit,
        "flag": flag,
    }
    for field in fields.values():
        warnings.extend(field.get("warnings", []))

    if test_meta.get("normalization_status") == "unresolved":
        warnings.append("unresolved_test_name")
    if (merge_metadata or {}).get("was_merged"):
        warnings.append("merged_row_review_recommended")
    alignment_warnings = list((merge_metadata or {}).get("alignment_warnings") or [])
    warnings.extend(alignment_warnings)
    ambiguous_field_evidence = list((merge_metadata or {}).get("ambiguous_field_evidence") or [])
    ignored_noise_tokens = list((merge_metadata or {}).get("ignored_noise_tokens") or [])

    review_status = row_review_status(
        rejected=rejected,
        row_role=row_role,
        field_statuses={key: value.get("status") for key, value in fields.items()},
        warnings=warnings,
        unresolved_test_name=test_meta.get("normalization_status") == "unresolved",
    )

    return {
        "raw_test_name": original_cells.get("test_name"),
        "canonical_name": test_meta.get("canonical_name"),
        "test_code": test_meta.get("test_code"),
        "kbs_test_id": test_meta.get("kbs_test_id"),
        "normalization_status": test_meta.get("normalization_status"),
        "result": result,
        "reference_range": reference,
        "unit": unit,
        "flag": flag,
        "field_confidences": confidences,
        "validation_warnings": sorted(set(warnings)),
        "review_status": review_status,
        "review_reasons": sorted(set(warnings)),
        "source_evidence": {
            "raw_cells": dict(original_cells),
            "normalized_cells": dict(normalized_cells),
            "cell_tokens": cell_tokens,
            "multi_row_evidence": list((merge_metadata or {}).get("multi_row_evidence") or []),
            "ambiguous_field_evidence": ambiguous_field_evidence,
            "ignored_noise_tokens": ignored_noise_tokens,
            "alignment_warnings": alignment_warnings,
            "confidence_method": "minimum_source_token_confidence_per_field",
        },
    }


def row_review_status(
    *,
    rejected: bool,
    row_role: str,
    field_statuses: dict[str, str],
    warnings: list[str],
    unresolved_test_name: bool,
) -> str:
    if rejected or row_role in {"section_heading", "comment", "narrative", "footer", "noise"}:
        return "rejected"
    critical = {
        "critically_low_result_confidence",
        "unparseable_result",
        "malformed_reference_range",
        "reversed_reference_range",
        "numeric_only_unit",
        "field_alignment_suspected",
        "missing_result",
        "ambiguous_row_assignment",
    }
    if unresolved_test_name or critical & set(warnings):
        return "needs_review"
    if any(status in {"invalid", "ambiguous", "needs_review", "invalid_or_misaligned"} for status in field_statuses.values()):
        return "needs_review"
    if warnings:
        return "accepted_with_warnings"
    return "accepted"
