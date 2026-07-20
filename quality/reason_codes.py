from __future__ import annotations

from dataclasses import dataclass
from typing import Any


@dataclass(frozen=True)
class ReasonDefinition:
    code: str
    severity: str
    category: str
    description: str
    affects_confidence: bool
    affects_review_priority: bool


REASON_DEFINITIONS = {
    "source_confidence_missing": ReasonDefinition("source_confidence_missing", "medium", "source", "OCR source confidence is unavailable for OCR-derived text.", True, True),
    "source_confidence_low": ReasonDefinition("source_confidence_low", "medium", "source", "OCR source confidence is weak.", True, True),
    "source_confidence_very_low": ReasonDefinition("source_confidence_very_low", "high", "source", "OCR source confidence is very weak.", True, True),
    "native_pdf_no_ocr_confidence": ReasonDefinition("native_pdf_no_ocr_confidence", "info", "source", "Native PDF text has no OCR recognition confidence.", False, False),
    "mixed_source_evidence": ReasonDefinition("mixed_source_evidence", "low", "source", "The document contains multiple extraction source types.", True, True),
    "conflicting_source_evidence": ReasonDefinition("conflicting_source_evidence", "critical", "source", "Conflicting source evidence was detected.", True, True),
    "header_incomplete": ReasonDefinition("header_incomplete", "medium", "structure", "Detected header is incomplete or missing required columns.", True, True),
    "header_ambiguous": ReasonDefinition("header_ambiguous", "medium", "structure", "Header detection is ambiguous.", True, True),
    "column_layout_fallback": ReasonDefinition("column_layout_fallback", "medium", "structure", "Column alignment used fallback geometry.", True, True),
    "field_assignment_ambiguous": ReasonDefinition("field_assignment_ambiguous", "high", "structure", "Field token assignment is ambiguous.", True, True),
    "field_assignment_untrusted": ReasonDefinition("field_assignment_untrusted", "high", "structure", "Field token assignment is untrusted.", True, True),
    "token_spans_multiple_rows": ReasonDefinition("token_spans_multiple_rows", "high", "structure", "A token appears to span multiple rows.", True, True),
    "row_alignment_warning": ReasonDefinition("row_alignment_warning", "medium", "structure", "Row alignment emitted a warning.", True, True),
    "missing_test_name": ReasonDefinition("missing_test_name", "high", "structure", "The row is missing a test name.", True, True),
    "missing_result": ReasonDefinition("missing_result", "high", "structure", "The row is missing a result value.", True, True),
    "missing_unit": ReasonDefinition("missing_unit", "medium", "structure", "The row is missing a unit.", True, True),
    "missing_reference_range": ReasonDefinition("missing_reference_range", "low", "structure", "The row is missing a reference range.", True, True),
    "unexpected_extra_token": ReasonDefinition("unexpected_extra_token", "low", "structure", "Unexpected extra token evidence was detected.", True, True),
    "row_merge_low_confidence": ReasonDefinition("row_merge_low_confidence", "medium", "structure", "Merged row evidence is weak.", True, True),
    "structural_heading_suspected": ReasonDefinition("structural_heading_suspected", "high", "structure", "A structural heading may have been emitted as a row.", True, True),
    "comment_or_metadata_suspected": ReasonDefinition("comment_or_metadata_suspected", "high", "structure", "A comment or metadata line may have been emitted as a row.", True, True),
    "test_name_exact": ReasonDefinition("test_name_exact", "info", "semantic", "Test name matched the registry canonical name exactly.", False, False),
    "test_name_alias_exact": ReasonDefinition("test_name_alias_exact", "info", "semantic", "Test name matched an exact registry alias.", False, False),
    "test_name_fuzzy": ReasonDefinition("test_name_fuzzy", "medium", "semantic", "Test name used safe fuzzy normalization.", True, True),
    "test_name_unmatched": ReasonDefinition("test_name_unmatched", "high", "semantic", "Test name did not resolve to the registry.", True, True),
    "result_valid": ReasonDefinition("result_valid", "info", "semantic", "Result parsed successfully.", False, False),
    "result_unparseable": ReasonDefinition("result_unparseable", "high", "semantic", "Result could not be parsed.", True, True),
    "reference_range_valid": ReasonDefinition("reference_range_valid", "info", "semantic", "Reference range parsed successfully.", False, False),
    "reference_range_unparseable": ReasonDefinition("reference_range_unparseable", "medium", "semantic", "Reference range could not be parsed.", True, True),
    "unit_valid": ReasonDefinition("unit_valid", "info", "semantic", "Unit validated or normalized successfully.", False, False),
    "unit_unknown": ReasonDefinition("unit_unknown", "medium", "semantic", "Unit is unknown or only plausibly valid.", True, True),
    "flag_unknown": ReasonDefinition("flag_unknown", "low", "semantic", "Flag is present but unknown.", True, True),
    "rtl_comparator_normalized": ReasonDefinition("rtl_comparator_normalized", "info", "semantic", "A visually reversed RTL comparator was normalized safely.", True, True),
    "numeric_text_suspicious": ReasonDefinition("numeric_text_suspicious", "medium", "semantic", "Numeric text looks suspicious.", True, True),
    "page_empty": ReasonDefinition("page_empty", "info", "page", "Page is empty or has no table content.", False, False),
    "page_non_table": ReasonDefinition("page_non_table", "info", "page", "Page appears to contain non-table content.", False, False),
    "page_partial": ReasonDefinition("page_partial", "medium", "page", "Page processing produced partial results.", True, True),
    "page_failed": ReasonDefinition("page_failed", "critical", "page", "Page processing failed.", True, True),
    "low_row_count": ReasonDefinition("low_row_count", "medium", "page", "Page or document has fewer rows than expected for a medical table.", True, True),
    "high_review_row_ratio": ReasonDefinition("high_review_row_ratio", "high", "page", "High ratio of rows require review.", True, True),
    "missing_required_columns": ReasonDefinition("missing_required_columns", "high", "page", "Required table columns are missing.", True, True),
    "inconsistent_column_layout": ReasonDefinition("inconsistent_column_layout", "medium", "page", "Column layout is inconsistent.", True, True),
    "mixed_page_sources": ReasonDefinition("mixed_page_sources", "low", "document", "Document contains mixed extraction sources.", True, True),
    "document_partial": ReasonDefinition("document_partial", "medium", "document", "Document status is partial.", True, True),
    "document_has_failed_pages": ReasonDefinition("document_has_failed_pages", "critical", "document", "Document contains failed pages.", True, True),
    "document_has_no_rows": ReasonDefinition("document_has_no_rows", "critical", "document", "Document contains no usable medical rows.", True, True),
    "document_requires_review": ReasonDefinition("document_requires_review", "medium", "document", "Document contains reviewable evidence.", True, True),
}


def reason(code: str, evidence: dict[str, Any] | None = None) -> dict[str, Any]:
    definition = REASON_DEFINITIONS.get(
        code,
        ReasonDefinition(code, "medium", "unknown", code.replace("_", " "), True, True),
    )
    item = {
        "code": definition.code,
        "severity": definition.severity,
        "category": definition.category,
        "description": definition.description,
        "affects_confidence": definition.affects_confidence,
        "affects_review_priority": definition.affects_review_priority,
    }
    if evidence:
        item["evidence"] = evidence
    return item


def reason_codes(reasons: list[dict[str, Any]]) -> list[str]:
    return list(dict.fromkeys(str(item.get("code")) for item in reasons if item.get("code")))

