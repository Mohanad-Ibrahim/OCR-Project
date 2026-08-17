import re
from difflib import SequenceMatcher

from layout.text_direction import normalize_arabic_digits
from medical_registry.loader import RegistryAliasMatch, RegistryTest, get_default_registry
from utils.text import normalize_text
from postprocessing.dictionaries import UNIT_DICTIONARY
from postprocessing.row_roles import (
    cleanup_role_text,
    is_known_comment_or_narrative,
    is_known_section_heading,
    is_punctuation_or_noise,
)


NORMALIZATION_STATUSES = {
    "exact",
    "alias_exact",
    "context_exact",
    "fuzzy_safe",
    "unresolved",
    "rejected_non_result",
}


def similarity(a: str, b: str) -> float:
    a = normalize_text(a)
    b = normalize_text(b)

    if not a or not b:
        return 0.0

    if a == b:
        return 1.0

    if a in b or b in a:
        return 0.92

    return SequenceMatcher(None, a, b).ratio()


def normalize_spaces(text: str | None) -> str | None:
    if text is None:
        return None

    text = str(text).strip()
    text = re.sub(r"\s+", " ", text)

    return text if text else None


def normalize_number_text(text: str | None) -> str | None:
    if text is None:
        return None

    text = normalize_arabic_digits(str(text).strip())

    replacements = {
        "O": "0",
        "o": "0",
        "٠": "0",
        "١": "1",
        "٢": "2",
        "٣": "3",
        "٤": "4",
        "٥": "5",
        "٦": "6",
        "٧": "7",
        "٨": "8",
        "٩": "9",
        "٫": ".",
        ",": ".",
    }

    for old, new in replacements.items():
        text = text.replace(old, new)

    text = re.sub(r"\s+", "", text)

    return text if text else None


def safe_name_key(text: str | None) -> str:
    key = cleanup_role_text(text)
    key = key.replace("#", " # ")
    key = key.replace("%", " % ")
    key = re.sub(r"\s+", " ", key).strip()
    return key


def compact_name_key(text: str | None) -> str:
    return re.sub(r"[^a-z0-9\u0600-\u06FF]+", "", safe_name_key(text))


def _test_meta(
    *,
    raw_value: str | None,
    canonical_value: str | None,
    test_code: str | None = None,
    kbs_test_id: str | None = None,
    match_method: str,
    match_score: float,
    matched_alias: str | None,
    normalization_status: str,
    warnings: list[str] | None = None,
) -> dict:
    canonical_name = canonical_value
    if normalization_status in {"unresolved", "rejected_non_result"}:
        canonical_name = None

    # kbs_test_id is only a meaningful cross-reference alongside a resolved identity;
    # an unresolved/rejected match must not carry one through even if a fuzzy
    # candidate happened to have one.
    if normalization_status in {"unresolved", "rejected_non_result"}:
        kbs_test_id = None

    return {
        "raw_value": raw_value,
        "canonical_value": canonical_value,
        "canonical_name": canonical_name,
        "test_code": test_code,
        "kbs_test_id": kbs_test_id,
        "match_method": match_method,
        "match_score": round(float(match_score), 4),
        "matched_alias": matched_alias,
        "normalization_status": normalization_status,
        "warnings": warnings or [],
        "changed": canonical_value != raw_value,
        "score": round(float(match_score), 4),
    }


def _markers_compatible(source_key: str, alias_key: str) -> bool:
    for marker in ("#", "%"):
        if marker in alias_key and marker not in source_key:
            return False
        if marker in source_key and marker not in alias_key:
            return False
    return True


def _unit_indicates_absolute(unit_text: str | None) -> bool:
    key = safe_name_key(unit_text)
    compact = compact_name_key(unit_text)
    absolute_markers = ["x1000", "10 3", "1000 cumm", "cumm", "cu mm", "cell cumm"]
    return any(marker in key or marker in compact for marker in absolute_markers)


def _unit_families(unit_text: str | None) -> set[str]:
    raw_unit = str(unit_text or "")
    key = safe_name_key(unit_text)
    compact = compact_name_key(unit_text)
    families: set[str] = set()

    if "%" in raw_unit or key in {"percent", "percentage"}:
        families.add("percent")
    if _unit_indicates_absolute(unit_text):
        families.update({"absolute_count", "cells_per_volume"})
    if "mg" in compact or "gdl" in compact or "mgdl" in compact:
        families.add("mass_concentration")
    if "mmol" in compact or "meql" in compact:
        families.add("molar_concentration")
    if key in {"fl", "f l"}:
        families.add("volume")
    if key == "pg":
        families.add("mass")

    return families


def _markerless_key(text: str | None) -> str:
    key = safe_name_key(text)
    key = key.replace("#", " ").replace("%", " ")
    return re.sub(r"\s+", " ", key).strip()


def _raw_markers(text: str | None, unit_text: str | None) -> set[str]:
    raw_text = str(text or "").lower()
    raw_unit = str(unit_text or "").lower()
    key = safe_name_key(text)
    markers = set()

    if "#" in raw_text:
        markers.add("#")
    if "%" in raw_text or "%" in raw_unit:
        markers.add("%")
    if "absolute" in key or "abs " in f"{key} ":
        markers.add("absolute")

    return markers


def _context_rule_matches(test: RegistryTest, markers: set[str], unit_families: set[str]) -> bool:
    rules = test.context_rules
    forbidden = set(rules.get("forbidden_markers", ()))
    if markers & forbidden:
        return False

    required_markers = set(rules.get("required_markers", ()))
    allowed_unit_families = set(rules.get("allowed_unit_families", ()))
    marker_match = bool(markers & required_markers) if required_markers else False
    unit_match = bool(unit_families & allowed_unit_families) if allowed_unit_families else False

    return marker_match or unit_match


def _context_aware_registry_match(text: str, unit_text: str | None, registry=None) -> RegistryAliasMatch | None:
    registry = registry or get_default_registry()
    key = safe_name_key(text)
    context_key = _markerless_key(text)
    candidates = registry.indexes.context_candidates.get(context_key) or registry.indexes.context_candidates.get(key) or ()
    if not candidates:
        return None

    markers = _raw_markers(text, unit_text)
    families = _unit_families(unit_text)
    matches = [test for test in candidates if _context_rule_matches(test, markers, families)]

    if len(matches) != 1:
        return None

    return RegistryAliasMatch(test=matches[0], alias=context_key)


def _registry_match_meta(
    *,
    raw_value: str,
    match: RegistryAliasMatch,
    match_method: str,
    normalization_status: str,
) -> tuple[str, dict]:
    test = match.test
    return test.canonical_name, _test_meta(
        raw_value=raw_value,
        canonical_value=test.canonical_name,
        test_code=test.test_code,
        kbs_test_id=test.kbs_test_id,
        match_method=match_method,
        match_score=1.0,
        matched_alias=match.alias,
        normalization_status=normalization_status,
    )


def _canonical_registry_match(text: str, registry=None) -> RegistryAliasMatch | None:
    registry = registry or get_default_registry()
    key = safe_name_key(text)
    test = registry.indexes.canonical_exact.get(key)
    if test is not None:
        return RegistryAliasMatch(test=test, alias=test.canonical_name)
    return None


def _exact_registry_alias_match(text: str, registry=None) -> RegistryAliasMatch | None:
    registry = registry or get_default_registry()
    exact_key = re.sub(r"\s+", " ", str(text or "").strip().lower())
    return registry.indexes.alias_exact.get(exact_key)


def _normalized_registry_alias_match(text: str, registry=None) -> RegistryAliasMatch | None:
    registry = registry or get_default_registry()
    key = safe_name_key(text)
    return registry.indexes.normalized_alias_exact.get(key)


def _compact_registry_alias_match(text: str, registry=None) -> RegistryAliasMatch | None:
    registry = registry or get_default_registry()
    key = safe_name_key(text)
    compact = compact_name_key(text)
    match = registry.indexes.compact_alias_exact.get(compact)
    if match is None:
        return None
    if not _markers_compatible(key, safe_name_key(match.alias)):
        return None
    return match


def _safe_fuzzy_allowed(text: str, score: float, best_alias: str | None, best_name: str) -> bool:
    key = safe_name_key(text)
    if score < 0.88:
        return False
    if len(key) < 4:
        return False
    if is_known_section_heading(text) or is_known_comment_or_narrative(text):
        return False
    if is_punctuation_or_noise(text):
        return False
    if best_alias and len(safe_name_key(best_alias)) >= 4:
        return True
    return best_name == text


def normalize_lab_test_name(
    text: str | None,
    min_score: float = 0.78,
    unit_text: str | None = None,
    confidence: float | None = None,
    registry=None,
) -> tuple[str | None, dict]:
    """
    Returns:
    - normalized test name
    - metadata about correction
    """

    text = normalize_spaces(text)
    registry = registry or get_default_registry()

    if not text:
        return None, _test_meta(
            raw_value=text,
            canonical_value=None,
            match_method="rejected_empty",
            match_score=0.0,
            matched_alias=None,
            normalization_status="rejected_non_result",
            warnings=["empty test name"],
        )

    if is_punctuation_or_noise(text):
        return text, _test_meta(
            raw_value=text,
            canonical_value=text,
            match_method="rejected_noise",
            match_score=0.0,
            matched_alias=None,
            normalization_status="rejected_non_result",
            warnings=["punctuation-only or non-medical OCR noise"],
        )

    if confidence is not None and confidence < 0.4 and (is_known_section_heading(text) or is_known_comment_or_narrative(text)):
        return text, _test_meta(
            raw_value=text,
            canonical_value=text,
            match_method="rejected_low_confidence",
            match_score=0.0,
            matched_alias=None,
            normalization_status="rejected_non_result",
            warnings=["low-confidence non-result candidate"],
        )

    if is_known_section_heading(text) or is_known_comment_or_narrative(text):
        return text, _test_meta(
            raw_value=text,
            canonical_value=text,
            match_method="rejected_non_result",
            match_score=0.0,
            matched_alias=None,
            normalization_status="rejected_non_result",
            warnings=["known section heading or narrative phrase"],
        )

    canonical_exact = _canonical_registry_match(text, registry)
    if canonical_exact is not None:
        return _registry_match_meta(
            raw_value=text,
            match=canonical_exact,
            match_method="canonical_exact",
            normalization_status="exact",
        )

    alias_match = _exact_registry_alias_match(text, registry)
    if alias_match is not None:
        return _registry_match_meta(
            raw_value=text,
            match=alias_match,
            match_method="alias_exact",
            normalization_status="alias_exact",
        )

    normalized_alias_match = _normalized_registry_alias_match(text, registry)
    if normalized_alias_match is not None:
        return _registry_match_meta(
            raw_value=text,
            match=normalized_alias_match,
            match_method="normalized_alias_exact",
            normalization_status="alias_exact",
        )

    compact_alias_match = _compact_registry_alias_match(text, registry)
    if compact_alias_match is not None:
        return _registry_match_meta(
            raw_value=text,
            match=compact_alias_match,
            match_method="compact_alias_exact",
            normalization_status="alias_exact",
        )

    context_match = _context_aware_registry_match(text, unit_text, registry)
    if context_match is not None:
        return _registry_match_meta(
            raw_value=text,
            match=context_match,
            match_method="context_exact",
            normalization_status="context_exact",
        )

    if registry.indexes.context_candidates.get(_markerless_key(text)):
        return text, _test_meta(
            raw_value=text,
            canonical_value=text,
            match_method="unresolved_context_required",
            match_score=0.0,
            matched_alias=None,
            normalization_status="unresolved",
            warnings=["context-dependent test name requires marker or unit context"],
        )

    if confidence is not None and confidence < 0.4:
        return text, _test_meta(
            raw_value=text,
            canonical_value=text,
            match_method="unresolved_low_confidence",
            match_score=0.0,
            matched_alias=None,
            normalization_status="unresolved",
            warnings=["low-confidence test name was not fuzzy-normalized"],
        )

    best_name = text
    best_alias = None
    best_test_code = None
    best_kbs_test_id = None
    best_score = 0.0

    for alias_match in registry.indexes.fuzzy_aliases:
        score = similarity(text, alias_match.alias)

        if score > best_score:
            best_name = alias_match.test.canonical_name
            best_alias = alias_match.alias
            best_test_code = alias_match.test.test_code
            best_kbs_test_id = alias_match.test.kbs_test_id
            best_score = score

    if best_score >= min_score and _safe_fuzzy_allowed(text, best_score, best_alias, best_name):
        return best_name, _test_meta(
            raw_value=text,
            canonical_value=best_name,
            test_code=best_test_code,
            kbs_test_id=best_kbs_test_id,
            match_method="safe_fuzzy",
            match_score=best_score,
            matched_alias=best_alias,
            normalization_status="fuzzy_safe",
        )

    return text, _test_meta(
        raw_value=text,
        canonical_value=text,
        match_method="unresolved",
        match_score=best_score,
        matched_alias=best_alias,
        normalization_status="unresolved",
        warnings=["no safe exact, alias, context, or fuzzy match"],
    )


def normalize_unit(
    text: str | None,
    min_score: float = 0.75,
) -> tuple[str | None, dict]:
    text = normalize_spaces(text)

    if not text:
        return None, {
            "changed": False,
            "score": 0.0,
            "matched_alias": None,
        }

    best_unit = text
    best_alias = None
    best_score = 0.0

    for canonical_unit, aliases in UNIT_DICTIONARY.items():
        candidates = [canonical_unit] + aliases

        for alias in candidates:
            score = similarity(text, alias)

            if score > best_score:
                best_unit = canonical_unit
                best_alias = alias
                best_score = score

    if best_score >= min_score:
        return best_unit, {
            "changed": best_unit != text,
            "score": round(best_score, 4),
            "matched_alias": best_alias,
        }

    return text, {
        "changed": False,
        "score": round(best_score, 4),
        "matched_alias": best_alias,
    }


def normalize_result_value(text: str | None) -> tuple[str | None, dict]:
    text = normalize_spaces(text)

    if not text:
        return None, {
            "type": None,
            "changed": False,
        }

    normalized = normalize_text(text)

    qualitative_values = {
        "negative": "Negative",
        "neg": "Negative",
        "positive": "Positive",
        "pos": "Positive",
        "reactive": "Reactive",
        "non reactive": "Non-reactive",
        "nonreactive": "Non-reactive",
        "present": "Present",
        "absent": "Absent",
        "trace": "Trace",
        "normal": "Normal",
    }

    if normalized in qualitative_values:
        return qualitative_values[normalized], {
            "type": "qualitative",
            "changed": qualitative_values[normalized] != text,
        }

    numeric = normalize_number_text(text)

    if numeric and re.fullmatch(r"[<>]?\d+(\.\d+)?", numeric):
        return numeric, {
            "type": "numeric",
            "changed": numeric != text,
        }

    # Sometimes result contains value + flag, like 12.5 H
    match = re.fullmatch(r"([<>]?\d+(\.\d+)?)([hlHL])", numeric or "")
    if match:
        value = match.group(1)
        flag = match.group(3).upper()

        return value, {
            "type": "numeric_with_flag",
            "flag": flag,
            "changed": True,
        }

    return text, {
        "type": "unknown",
        "changed": False,
    }


def normalize_reference_range(text: str | None) -> tuple[str | None, dict]:
    text = normalize_spaces(text)

    if not text:
        return None, {
            "type": None,
            "changed": False,
        }

    cleaned = normalize_arabic_digits(text)
    cleaned = cleaned.replace("–", "-").replace("—", "-")
    cleaned = cleaned.replace("to", "-")
    cleaned = cleaned.replace("TO", "-")
    cleaned = cleaned.replace("إلى", "-").replace("الى", "-")
    cleaned = re.sub(r"\s*-\s*", " - ", cleaned)
    cleaned = re.sub(r"\s+", " ", cleaned).strip()

    normalized = normalize_text(cleaned)

    qualitative_ranges = {
        "negative": "Negative",
        "non reactive": "Non-reactive",
        "nonreactive": "Non-reactive",
        "normal": "Normal",
    }

    if normalized in qualitative_ranges:
        return qualitative_ranges[normalized], {
            "type": "qualitative",
            "changed": qualitative_ranges[normalized] != text,
        }

    return cleaned, {
        "type": "range_or_text",
        "changed": cleaned != text,
    }


def normalize_flag(text: str | None) -> tuple[str | None, dict]:
    text = normalize_spaces(text)

    if not text:
        return None, {
            "changed": False,
        }

    normalized = normalize_text(text)

    flag_map = {
        "h": "H",
        "high": "H",
        "hi": "H",
        "l": "L",
        "low": "L",
        "lo": "L",
        "normal": "Normal",
        "n": "Normal",
        "مرتفع": "H",
        "منخفض": "L",
        "طبيعي": "Normal",
        "حرج": "Critical",
        "موجب": "Positive",
        "ايجابي": "Positive",
        "سلبي": "Negative",
        "سالب": "Negative",
    }

    if normalized in flag_map:
        return flag_map[normalized], {
            "changed": flag_map[normalized] != text,
        }

    return text, {
        "changed": False,
    }
