import re
from typing import Any

from layout.text_direction import normalize_for_matching


SECTION_HEADINGS = {
    "differential count",
    "morphological evaluation",
    "blood count without indices",
    "complete blood count",
    "differential leucocyte count",
    "differential leucocyte count %",
    "differential leucocyte count absolute",
    "صوره الدم الكامله",
    "تعداد الدم الكامل",
    "عد الدم الكامل",
    "تحليل الدم الكامل",
    "العد التفريقي",
    "العد التفريقي للكريات البيضاء",
    "مؤشرات كريات الدم الحمراء",
    "مؤشرات الصفائح",
    "تقييم مورفولوجي",
    "فحوصات السكري",
    "تحاليل السكري",
    "سكر الدم",
    "ملف السكري",
    "نهايه التقرير",
    "النتيجه",
    "المجال المرجعي",
}

COMPACT_SECTION_HEADINGS = {
    "differentialcount",
    "differentialleucocytecount",
    "differentialleucocytecount%",
    "differentialleucocytecountabsolute",
    "morphologicalevaluation",
    "bloodcountwithoutindices",
    "completebloodcount",
    "صورهالدمالكامله",
    "تعدادالدمالكامل",
    "عدالدمالكامل",
    "تحليلالدمالكامل",
    "العدالتفريقي",
    "العدالتفريقيللكرياتالبيضاء",
    "مؤشراتكرياتالدمالحمراء",
    "مؤشراتالصفائح",
    "تقييممورفولوجي",
    "فحوصاتالسكري",
    "تحاليلالسكري",
    "سكرالدم",
    "ملفالسكري",
    "نهايهالتقرير",
    "النتيجه",
    "المجالالمرجعي",
}

COMMENT_OR_NARRATIVE_PHRASES = {
    "comments",
    "anisocytosis",
    "platelet count has been verified corrected manually",
    "sample has been processed on fully automated blood cell analyser",
    "sample has been processed on fully automated blood cell analyzer",
    "end of report",
    "endofreport",
    "تعليقات",
    "ملاحظات",
    "ملاحظه",
    "نهايه التقرير",
    "تمت معالجه العينه",
    "اسم المريض",
    "التاريخ",
    "العمر",
    "رقم المريض",
    "الجنس",
    "الطبيب",
    "الطبيب المحول",
    "تاريخ السحب",
    "تاريخ النتيجه",
    "تاريخ التقرير",
    "المختبر",
    "رقم العينه",
}


def cleanup_role_text(text: str | None) -> str:
    normalized = normalize_for_matching(text)
    normalized = normalized.replace("_", " ")
    normalized = normalized.replace("-", " ")
    normalized = normalized.replace(".", " ")
    normalized = normalized.replace(":", " ")
    normalized = normalized.replace("/", " ")
    normalized = re.sub(r"\([^)]*\)", " ", normalized)
    normalized = re.sub(r"[^a-z0-9\u0600-\u06FF#%]+", " ", normalized)
    return re.sub(r"\s+", " ", normalized).strip()


def compact_role_text(text: str | None) -> str:
    cleaned = cleanup_role_text(text)
    return re.sub(r"[^a-z0-9\u0600-\u06FF%#]+", "", cleaned)


def has_meaningful_letters(text: str | None) -> bool:
    return bool(re.search(r"[A-Za-z\u0600-\u06FF]", str(text or "")))


def is_punctuation_or_noise(text: str | None) -> bool:
    raw = str(text or "").strip()
    if not raw:
        return True
    if not has_meaningful_letters(raw):
        return True

    cleaned = cleanup_role_text(raw)
    if not cleaned:
        return True

    letters = re.findall(r"[A-Za-z\u0600-\u06FF]", raw)
    return len(letters) == 0


def is_known_section_heading(text: str | None) -> bool:
    cleaned = cleanup_role_text(text)
    compact = compact_role_text(text)
    if cleaned in SECTION_HEADINGS:
        return True
    if compact in COMPACT_SECTION_HEADINGS:
        return True
    return any(cleaned.startswith(heading) and len(cleaned) <= len(heading) + 4 for heading in SECTION_HEADINGS)


def is_known_comment_or_narrative(text: str | None) -> bool:
    cleaned = cleanup_role_text(text)
    if not cleaned:
        return False
    return any(phrase in cleaned for phrase in COMMENT_OR_NARRATIVE_PHRASES)


def classify_row_role(
    *,
    test_name: str | None,
    result_value: str | None = None,
    raw_text: str | None = None,
    avg_confidence: float | None = None,
) -> tuple[str, list[str]]:
    warnings: list[str] = []
    combined = " ".join(str(part) for part in [test_name, result_value, raw_text] if part)

    if is_punctuation_or_noise(test_name):
        warnings.append("test name is empty, punctuation-only, or OCR noise")
        return "noise", warnings

    if avg_confidence is not None and avg_confidence < 0.4:
        if is_known_section_heading(test_name) or is_punctuation_or_noise(result_value):
            warnings.append("low-confidence section/noise row")
            return "noise", warnings

    if is_known_section_heading(test_name):
        warnings.append("known section heading")
        return "section_heading", warnings

    if is_known_comment_or_narrative(test_name) and not str(result_value or "").strip():
        warnings.append("known comment or narrative text")
        return "comment", warnings

    if is_known_comment_or_narrative(test_name) or is_known_comment_or_narrative(combined):
        if not _looks_like_legitimate_result(test_name, result_value):
            warnings.append("known comment or narrative text")
            return "comment", warnings

    if is_known_comment_or_narrative(raw_text):
        warnings.append("known footer or narrative text")
        return "narrative", warnings

    if not _looks_like_legitimate_result(test_name, result_value):
        return "unresolved", warnings

    return "medical_result", warnings


def _looks_like_legitimate_result(test_name: str | None, result_value: str | None) -> bool:
    if not has_meaningful_letters(test_name):
        return False
    if is_known_section_heading(test_name):
        return False
    if cleanup_role_text(test_name) in {"comments", "تعليقات", "ملاحظات"}:
        return False
    return bool(str(result_value or "").strip()) or bool(str(test_name or "").strip())


def is_non_result_row(row_or_cells: Any, metadata: dict[str, Any] | None = None) -> bool:
    if isinstance(row_or_cells, dict):
        cells = row_or_cells.get("cells", row_or_cells)
        raw_text = row_or_cells.get("raw_text")
        avg_confidence = row_or_cells.get("avg_confidence")
    else:
        cells = getattr(row_or_cells, "cells", {})
        raw_text = getattr(row_or_cells, "raw_text", None)
        avg_confidence = getattr(row_or_cells, "avg_confidence", None)

    role = (metadata or {}).get("row_role")
    if role is None:
        role, _ = classify_row_role(
            test_name=cells.get("test_name"),
            result_value=cells.get("result_value"),
            raw_text=raw_text,
            avg_confidence=avg_confidence,
        )
    return role in {"section_heading", "comment", "narrative", "footer", "noise"}
