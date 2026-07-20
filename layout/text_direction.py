from __future__ import annotations

import re
import unicodedata
from typing import Any, Iterable, TypeVar


T = TypeVar("T")

ARABIC_DIGIT_TRANSLATION = str.maketrans(
    {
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
        "۰": "0",
        "۱": "1",
        "۲": "2",
        "۳": "3",
        "۴": "4",
        "۵": "5",
        "۶": "6",
        "۷": "7",
        "۸": "8",
        "۹": "9",
        "٫": ".",
        "٬": "",
        "−": "-",
    }
)

ARABIC_CHAR_PATTERN = re.compile(r"[\u0600-\u06FF\u0750-\u077F\u08A0-\u08FF\uFB50-\uFDFF\uFE70-\uFEFF]")
LATIN_CHAR_PATTERN = re.compile(r"[A-Za-z]")
DIGIT_PATTERN = re.compile(r"[0-9٠-٩۰-۹]")
LETTER_PATTERN = re.compile(r"[A-Za-z\u0600-\u06FF\u0750-\u077F\u08A0-\u08FF\uFB50-\uFDFF\uFE70-\uFEFF]")

ARABIC_MARKS = "".join(chr(code) for code in range(0x0610, 0x061B)) + "".join(
    chr(code) for code in range(0x064B, 0x0660)
)
ARABIC_MARK_TRANSLATION = str.maketrans("", "", ARABIC_MARKS + "\u0640")


def normalize_arabic_digits(text: str | None) -> str:
    return str(text or "").translate(ARABIC_DIGIT_TRANSLATION)


def normalize_arabic_letters(text: str | None) -> str:
    value = unicodedata.normalize("NFKC", str(text or ""))
    value = value.translate(ARABIC_MARK_TRANSLATION)
    replacements = {
        "أ": "ا",
        "إ": "ا",
        "آ": "ا",
        "ى": "ي",
        "ة": "ه",
        "ؤ": "و",
        "ئ": "ي",
    }
    for old, new in replacements.items():
        value = value.replace(old, new)
    return value


def normalize_for_matching(text: str | None) -> str:
    value = normalize_arabic_digits(normalize_arabic_letters(text)).lower().strip()
    value = value.replace("_", " ")
    value = value.replace("-", " ")
    value = value.replace(".", " ")
    value = value.replace(":", " ")
    value = value.replace("/", " / ")
    value = re.sub(r"[^\w\s\u0600-\u06FF\u0750-\u077F\u08A0-\u08FF/٪%#]", " ", value)
    return re.sub(r"\s+", " ", value).strip()


def normalize_arabic_punctuation_spacing(text: str | None) -> str:
    value = str(text or "").strip()
    value = value.replace("،", ",").replace("؛", ";").replace("؟", "?")
    value = re.sub(r"\s+([,;:%٪])", r"\1", value)
    value = re.sub(r"([,;:])(?=\S)", r"\1 ", value)
    value = re.sub(r"\s+", " ", value).strip()
    return value


def contains_arabic(text: str | None) -> bool:
    return any(
        ARABIC_CHAR_PATTERN.match(char)
        and unicodedata.category(char).startswith("L")
        for char in str(text or "")
    )


def contains_latin(text: str | None) -> bool:
    return bool(LATIN_CHAR_PATTERN.search(str(text or "")))


def contains_digit(text: str | None) -> bool:
    return bool(DIGIT_PATTERN.search(str(text or ""))) or any(char.isdigit() for char in str(text or ""))


def classify_text_script(text: str | None) -> str:
    value = str(text or "")
    has_arabic = contains_arabic(value)
    has_latin = contains_latin(value)
    has_digit = contains_digit(value)
    has_letter = has_arabic or has_latin

    if has_arabic and has_latin:
        return "mixed"
    if has_arabic:
        return "arabic"
    if has_latin:
        return "latin"
    if has_digit and not has_letter:
        return "numeric"
    return "neutral"


def dominant_direction(text: str | None) -> str:
    script = classify_text_script(text)
    if script == "arabic":
        return "rtl"
    if script == "latin":
        return "ltr"
    if script == "mixed":
        return "mixed"
    return "neutral"


def _item_text(item: Any) -> str:
    return str(item.get("text") if isinstance(item, dict) else getattr(item, "text", ""))


def _item_cx(item: Any) -> float:
    return float(item.get("cx") if isinstance(item, dict) else getattr(item, "cx", 0.0))


def _item_cy(item: Any) -> float:
    return float(item.get("cy") if isinstance(item, dict) else getattr(item, "cy", 0.0))


def direction_from_tokens(tokens: Iterable[Any]) -> str:
    text = " ".join(_item_text(token) for token in tokens)
    direction = dominant_direction(text)
    if direction == "mixed":
        arabic_count = sum(1 for token in tokens if contains_arabic(_item_text(token)))
        latin_count = sum(1 for token in tokens if contains_latin(_item_text(token)))
        return "rtl" if arabic_count >= latin_count else "ltr"
    return direction


def logical_token_order(tokens: Iterable[T], direction: str | None = None) -> list[T]:
    items = list(tokens)
    resolved_direction = direction or direction_from_tokens(items)
    if resolved_direction == "rtl":
        return sorted(items, key=lambda token: (_item_cy(token), -_item_cx(token), _item_text(token)))
    return sorted(items, key=lambda token: (_item_cy(token), _item_cx(token), _item_text(token)))


def logical_text(tokens: Iterable[Any], direction: str | None = None) -> str:
    return " ".join(_item_text(token).strip() for token in logical_token_order(tokens, direction) if _item_text(token).strip()).strip()


def text_direction_metadata(text: str | None) -> dict[str, Any]:
    script = classify_text_script(text)
    direction = dominant_direction(text)
    return {
        "script": script,
        "direction": direction,
        "contains_arabic": contains_arabic(text),
        "contains_latin": contains_latin(text),
        "contains_digits": contains_digit(text),
        "mixed_script": script == "mixed",
    }
