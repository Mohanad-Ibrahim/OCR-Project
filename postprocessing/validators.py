import re


VALID_QUALITATIVE_RESULTS = {
    "Negative",
    "Positive",
    "Reactive",
    "Non-reactive",
    "Present",
    "Absent",
    "Trace",
    "Normal",
}


VALID_FLAGS = {
    "H",
    "L",
    "Normal",
}


def is_numeric_result(value: str | None) -> bool:
    if not value:
        return False

    return bool(re.fullmatch(r"[<>]?\d+(\.\d+)?", str(value).strip()))


def is_valid_result_value(value: str | None) -> bool:
    if not value:
        return False

    value = str(value).strip()

    if is_numeric_result(value):
        return True

    if value in VALID_QUALITATIVE_RESULTS:
        return True

    return False


def is_valid_unit(unit: str | None, valid_units: set[str]) -> bool:
    if not unit:
        return True

    return unit in valid_units


def is_valid_reference_range(value: str | None) -> bool:
    if not value:
        return True

    value = str(value).strip()

    patterns = [
        r"\d+(\.\d+)?\s*-\s*\d+(\.\d+)?",
        r"[<>]\s*\d+(\.\d+)?",
        r"\d+(\.\d+)?",
    ]

    for pattern in patterns:
        if re.fullmatch(pattern, value):
            return True

    if value in VALID_QUALITATIVE_RESULTS:
        return True

    return True


def is_valid_flag(flag: str | None) -> bool:
    if not flag:
        return True

    return flag in VALID_FLAGS