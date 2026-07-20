import re
from difflib import SequenceMatcher


def clean_text(text):
    if text is None:
        return ""
    return str(text).strip().lower().replace(" ", "").replace("-", "").replace("_", "")


def parse_number(value):
    if value is None:
        return None

    text = str(value).strip()

    # Arabic digits to English digits
    arabic_digits = str.maketrans("٠١٢٣٤٥٦٧٨٩", "0123456789")
    text = text.translate(arabic_digits)

    # Replace comma decimal separator
    text = text.replace(",", ".")

    # Keep first numeric value only
    match = re.search(r"[-+]?\d*\.?\d+", text)
    if not match:
        return None

    try:
        return float(match.group())
    except ValueError:
        return None


def similarity(a, b):
    return SequenceMatcher(None, clean_text(a), clean_text(b)).ratio()


def build_test_alias_index(kbs_tests):
    """
    Creates an index:
    alias/name/short_name -> internal test_id
    """
    index = {}

    for test_id, info in kbs_tests.items():
        candidates = [test_id]

        if info.get("name"):
            candidates.append(info["name"])

        if info.get("short_name"):
            candidates.append(info["short_name"])

        candidates.extend(info.get("aliases", []))

        for item in candidates:
            key = clean_text(item)
            if key:
                index[key] = test_id

    return index


def map_test_name_to_kbs_id(raw_name, alias_index, min_score=0.82):
    cleaned = clean_text(raw_name)

    if cleaned in alias_index:
        return alias_index[cleaned], 1.0

    best_test_id = None
    best_score = 0.0

    for alias, test_id in alias_index.items():
        score = similarity(cleaned, alias)
        if score > best_score:
            best_score = score
            best_test_id = test_id

    if best_score >= min_score:
        return best_test_id, best_score

    return None, best_score


def rows_to_kbs_payload(ocr_rows, kbs_tests, sex=None, age=None, min_score=0.82):
    alias_index = build_test_alias_index(kbs_tests)

    patient_values = {}
    mapped_rows = []
    unmapped_rows = []
    warnings = []

    for row in ocr_rows:
        cells = row.get("cells", row)

        raw_test_name = (
            cells.get("test_name")
            or cells.get("name")
            or cells.get("test")
            or ""
        )

        raw_value = (
            cells.get("result_value")
            or cells.get("value")
            or cells.get("result")
            or ""
        )

        raw_unit = cells.get("unit") or ""

        value = parse_number(raw_value)

        test_id, match_score = map_test_name_to_kbs_id(
            raw_test_name,
            alias_index,
            min_score=min_score
        )

        base_info = {
            "raw_test_name": raw_test_name,
            "raw_value": raw_value,
            "raw_unit": raw_unit,
            "mapped_test_id": test_id,
            "match_score": round(match_score, 3),
            "value": value,
            "unit": raw_unit,
            "ocr_confidence": row.get("ocr_confidence") or row.get("confidence")
        }

        if not test_id:
            unmapped_rows.append(base_info)
            continue

        if value is None:
            base_info["reason"] = "Could not parse numeric value"
            unmapped_rows.append(base_info)
            continue

        if not raw_unit:
            default_unit = kbs_tests.get(test_id, {}).get("unit")
            raw_unit = default_unit
            warnings.append(
                f"Missing unit for {raw_test_name}; used KBS default unit: {default_unit}"
            )

        patient_values[test_id] = {
            "value": value,
            "unit": raw_unit
        }

        base_info["unit"] = raw_unit
        mapped_rows.append(base_info)

    return {
        "patient_values": patient_values,
        "sex": sex,
        "age": age,
        "mapped_rows": mapped_rows,
        "unmapped_rows": unmapped_rows,
        "warnings": warnings
    }