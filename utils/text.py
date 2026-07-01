import re
from difflib import SequenceMatcher


ARABIC_DIGITS_MAP = str.maketrans("٠١٢٣٤٥٦٧٨٩٫٬", "0123456789.,")


def normalize_text(text: str) -> str:
    if text is None:
        return ""

    text = str(text)
    text = text.translate(ARABIC_DIGITS_MAP)
    text = text.lower().strip()

    text = text.replace("أ", "ا").replace("إ", "ا").replace("آ", "ا")
    text = text.replace("ة", "ه")
    text = text.replace("ى", "ي")

    text = text.replace("_", " ")
    text = text.replace("-", " ")
    text = text.replace(".", " ")
    text = text.replace(":", " ")
    text = text.replace("/", " / ")

    text = re.sub(r"[^\w\s\u0600-\u06FF/]", " ", text)
    text = re.sub(r"\s+", " ", text).strip()
    return text


def text_similarity(a: str, b: str) -> float:
    a = normalize_text(a)
    b = normalize_text(b)

    if not a or not b:
        return 0.0

    if a == b:
        return 1.0

    if a in b or b in a:
        return 0.92

    return SequenceMatcher(None, a, b).ratio()
