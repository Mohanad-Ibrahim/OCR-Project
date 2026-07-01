import re

from postprocessing.dictionaries import UNIT_DICTIONARY
from postprocessing.normalizers import normalize_unit, normalize_lab_test_name
from postprocessing.validators import (
    is_numeric_result,
    VALID_QUALITATIVE_RESULTS,
    VALID_FLAGS,
)


VALID_UNITS = set(UNIT_DICTIONARY.keys())


def looks_like_unit(text: str | None) -> bool:
    if not text:
        return False

    normalized_unit, meta = normalize_unit(text)

    if normalized_unit in VALID_UNITS and meta.get("score", 0) >= 0.75:
        return True

    return False


def looks_like_result_value(text: str | None) -> bool:
    if not text:
        return False

    value = str(text).strip()

    if is_numeric_result(value):
        return True

    if value in VALID_QUALITATIVE_RESULTS:
        return True

    normalized = value.lower().strip()

    qualitative_aliases = {
        "neg",
        "negative",
        "pos",
        "positive",
        "reactive",
        "non reactive",
        "non-reactive",
        "present",
        "absent",
        "trace",
        "normal",
    }

    return normalized in qualitative_aliases


def looks_like_reference_range(text: str | None) -> bool:
    if not text:
        return False

    value = str(text).strip()

    patterns = [
        r"\d+(\.\d+)?\s*-\s*\d+(\.\d+)?",
        r"[<>]\s*\d+(\.\d+)?",
        r"\d+(\.\d+)?\s*to\s*\d+(\.\d+)?",
        r"up\s*to\s*\d+(\.\d+)?",
    ]

    for pattern in patterns:
        if re.fullmatch(pattern, value, flags=re.IGNORECASE):
            return True

    return False


def looks_like_flag(text: str | None) -> bool:
    if not text:
        return False

    value = str(text).strip()

    if value in VALID_FLAGS:
        return True

    return value.lower() in {"h", "l", "high", "low", "hi", "lo"}


def looks_like_test_name(text: str | None) -> bool:
    if not text:
        return False

    value = str(text).strip()

    # أسماء التحاليل غالباً فيها حروف
    if not re.search(r"[A-Za-z\u0600-\u06FF]", value):
        return False

    # إذا كانت وحدة أو flag أو نتيجة، لا تعتبرها اسم تحليل
    if looks_like_unit(value):
        return False

    if looks_like_flag(value):
        return False

    if looks_like_result_value(value):
        return False

    normalized_name, meta = normalize_lab_test_name(value)

    if meta.get("score", 0) >= 0.78:
        return True

    # fallback: نص فيه حروف وطوله معقول
    return len(value) >= 2


def classify_cell_text(text: str | None) -> str | None:
    """
    Return the most likely column type for a text fragment.
    """

    if not text:
        return None

    # الترتيب مهم
    # الوحدة والـ flag لازم قبل test_name لأن فيهم حروف قصيرة
    if looks_like_unit(text):
        return "unit"

    if looks_like_flag(text):
        return "flag"

    if looks_like_reference_range(text):
        return "reference_range"

    if looks_like_result_value(text):
        return "result_value"

    if looks_like_test_name(text):
        return "test_name"

    return None


def is_text_compatible_with_column(text: str | None, column_key: str) -> bool:
    detected_type = classify_cell_text(text)

    if detected_type is None:
        return True

    return detected_type == column_key