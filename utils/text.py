from difflib import SequenceMatcher

from layout.text_direction import normalize_for_matching


def normalize_text(text: str) -> str:
    if text is None:
        return ""
    return normalize_for_matching(text)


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
