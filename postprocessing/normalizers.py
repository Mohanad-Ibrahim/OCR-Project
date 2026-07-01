import re
from difflib import SequenceMatcher

from utils.text import normalize_text
from postprocessing.dictionaries import LAB_TEST_DICTIONARY, UNIT_DICTIONARY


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

    text = str(text).strip()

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


def normalize_lab_test_name(
    text: str | None,
    min_score: float = 0.78,
) -> tuple[str | None, dict]:
    """
    Returns:
    - normalized test name
    - metadata about correction
    """

    text = normalize_spaces(text)

    if not text:
        return None, {
            "changed": False,
            "score": 0.0,
            "matched_alias": None,
        }

    best_name = text
    best_alias = None
    best_score = 0.0

    for canonical_name, aliases in LAB_TEST_DICTIONARY.items():
        candidates = [canonical_name] + aliases

        for alias in candidates:
            score = similarity(text, alias)

            if score > best_score:
                best_name = canonical_name
                best_alias = alias
                best_score = score

    if best_score >= min_score:
        return best_name, {
            "changed": best_name != text,
            "score": round(best_score, 4),
            "matched_alias": best_alias,
        }

    return text, {
        "changed": False,
        "score": round(best_score, 4),
        "matched_alias": best_alias,
    }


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

    cleaned = text
    cleaned = cleaned.replace("–", "-").replace("—", "-")
    cleaned = cleaned.replace("to", "-")
    cleaned = cleaned.replace("TO", "-")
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
    }

    if normalized in flag_map:
        return flag_map[normalized], {
            "changed": flag_map[normalized] != text,
        }

    return text, {
        "changed": False,
    }