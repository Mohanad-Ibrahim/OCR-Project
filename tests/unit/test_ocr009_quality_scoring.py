import json

from core.models import RawTableRow
from exporters.html_exporter import full_result_to_html_table
from exporters.json_exporter import rows_to_json
from postprocessing.field_validation import parse_reference_range, parse_result_value, validate_row_fields
from quality.reason_codes import REASON_DEFINITIONS
from quality.review_queue import build_review_queue
from quality.scoring import (
    aggregate_source_confidence,
    annotate_rows_with_quality,
    build_document_quality,
    build_page_quality,
    calibrate_source_value,
    normalize_rtl_comparator,
)


def token(text, confidence=0.98, source_type="ocr_rasterized_pdf", x=10, y=10):
    return {
        "text": text,
        "bbox": [x, y, x + 20, y + 10],
        "confidence": confidence,
        "cx": x + 10,
        "cy": y + 5,
        "source_type": source_type,
    }


def make_row(
    *,
    test_name="Hemoglobin",
    result_value="13.4",
    unit="g/dL",
    reference_range="13.0-17.0",
    flag=None,
    confidence=0.98,
    source_type="ocr_rasterized_pdf",
    normalization_status="exact",
    review_status=None,
    merge_metadata=None,
):
    cells = {
        "test_name": test_name,
        "result_value": result_value,
        "unit": unit,
        "reference_range": reference_range,
        "flag": flag,
    }
    cell_tokens = {
        key: ([] if value is None else [token(str(value), confidence=confidence, source_type=source_type, x=index * 50)])
        for index, (key, value) in enumerate(cells.items(), start=1)
    }
    metadata = {
        "text_direction": {"direction": "ltr", "line_direction": "ltr", "script": "latin"},
        "alignment_warnings": [],
        "ambiguous_field_evidence": [],
        "multi_row_evidence": [],
        **(merge_metadata or {}),
    }
    row = RawTableRow(
        row_id=0,
        line_id=1,
        raw_text=" ".join(str(value) for value in cells.values() if value),
        bbox=[0, 0, 300, 20],
        avg_confidence=confidence,
        cells=cells,
        cell_tokens=cell_tokens,
        merge_metadata=metadata,
    )
    validation = validate_row_fields(
        original_cells=cells,
        normalized_cells=cells,
        cell_tokens=cell_tokens,
        test_meta={
            "canonical_name": "Hemoglobin" if normalization_status != "unresolved" else None,
            "test_code": "CBC_HGB",
            "normalization_status": normalization_status,
        },
        row_role="data",
        rejected=False,
        merge_metadata=metadata,
    )
    if review_status:
        validation["review_status"] = review_status
    row.validation_metadata = validation
    annotate_rows_with_quality([row])
    return row


def test_reason_codes_are_centralized_with_required_metadata():
    item = REASON_DEFINITIONS["missing_result"]

    assert item.severity == "high"
    assert item.category == "structure"
    assert item.affects_confidence is True
    assert item.affects_review_priority is True


def test_high_ocr_confidence_calibrates_strongly():
    assert calibrate_source_value(0.99) >= 0.98


def test_moderate_confidence_calibrates_lower_than_high():
    assert calibrate_source_value(0.86) < calibrate_source_value(0.98)


def test_very_low_confidence_creates_high_severity_reason():
    aggregate = aggregate_source_confidence([token("12", confidence=0.35)])

    assert aggregate["availability"] == "available"
    assert aggregate["reasons"][0]["code"] == "source_confidence_very_low"
    assert aggregate["reasons"][0]["severity"] == "high"


def test_null_native_confidence_is_source_not_applicable():
    aggregate = aggregate_source_confidence([token("Hemoglobin", confidence=None, source_type="pdf_native_text")])

    assert aggregate["source"] is None
    assert aggregate["availability"] == "source_not_applicable"
    assert aggregate["reasons"][0]["code"] == "native_pdf_no_ocr_confidence"


def test_malformed_confidence_is_handled_safely():
    aggregate = aggregate_source_confidence([token("12", confidence="bad")])

    assert aggregate["source"] is None
    assert aggregate["availability"] == "missing"


def test_confidence_is_clamped():
    aggregate = aggregate_source_confidence([token("12", confidence=1.5), token("13", confidence=-0.5)])

    assert aggregate["aggregation"]["raw_min"] == 0.0
    assert aggregate["aggregation"]["raw_mean"] == 0.5


def test_multi_token_field_preserves_min_mean_median():
    aggregate = aggregate_source_confidence([token("A", 0.80), token("B", 0.90), token("C", 1.0)])

    assert aggregate["aggregation"]["raw_min"] == 0.8
    assert aggregate["aggregation"]["raw_mean"] == 0.9
    assert aggregate["aggregation"]["raw_median"] == 0.9
    assert aggregate["aggregation"]["token_count"] == 3


def test_long_test_name_is_not_penalized_by_token_count():
    row = make_row(test_name="Mean Corpuscular Hemoglobin Concentration", confidence=0.98)

    assert row.validation_metadata["field_confidence"]["test_name"]["calibrated"] >= 0.90


def test_exact_test_name_scores_high():
    row = make_row(normalization_status="exact")

    assert row.validation_metadata["field_confidence"]["test_name"]["semantic"] == 1.0


def test_alias_exact_test_name_scores_high():
    row = make_row(test_name="RBC", normalization_status="alias_exact")

    assert row.validation_metadata["field_confidence"]["test_name"]["semantic"] >= 0.95


def test_fuzzy_match_scores_lower():
    row = make_row(test_name="Hemoglobn", normalization_status="fuzzy_safe")

    assert row.validation_metadata["field_confidence"]["test_name"]["semantic"] < 0.80
    assert "test_name_fuzzy" in [item["code"] for item in row.validation_metadata["field_confidence"]["test_name"]["reasons"]]


def test_unmatched_test_name_requires_review():
    row = make_row(test_name="Unknown Test", normalization_status="unresolved")

    assert row.validation_metadata["row_quality"]["review_required"] is True
    assert "test_name_unmatched" in [item["code"] for item in row.validation_metadata["row_quality"]["reasons"]]


def test_valid_numeric_result_scores_high():
    row = make_row(result_value="13.4")

    assert row.validation_metadata["field_confidence"]["result_value"]["semantic"] == 1.0


def test_unparseable_result_scores_poor():
    row = make_row(result_value="SRNN")

    assert row.validation_metadata["field_confidence"]["result_value"]["semantic"] < 0.30
    assert row.validation_metadata["row_quality"]["review_required"] is True


def test_low_confidence_result_lowers_field_score():
    high = make_row(result_value="13.4", confidence=0.98)
    low = make_row(result_value="13.4", confidence=0.42)

    assert low.validation_metadata["field_confidence"]["result_value"]["calibrated"] < high.validation_metadata["field_confidence"]["result_value"]["calibrated"]


def test_ambiguous_assignment_lowers_structural_confidence():
    row = make_row(
        merge_metadata={
            "ambiguous_field_evidence": [{"field": "result_value", "text": "13.4"}],
            "alignment_warnings": ["field_alignment_suspected"],
        }
    )

    assert row.validation_metadata["field_confidence"]["result_value"]["structural"] < 0.50
    assert row.validation_metadata["row_quality"]["review_priority"] >= 78


def test_known_unit_scores_high():
    row = make_row(unit="g/dL")

    assert row.validation_metadata["field_confidence"]["unit"]["semantic"] >= 0.90


def test_unknown_unit_requires_review_evidence():
    row = make_row(unit="x1000/cumm")

    assert "unit_unknown" in [item["code"] for item in row.validation_metadata["field_confidence"]["unit"]["reasons"]]


def test_valid_range_scores_high():
    row = make_row(reference_range="13.0-17.0")

    assert row.validation_metadata["field_confidence"]["reference_range"]["semantic"] >= 0.90


def test_malformed_range_scores_lower():
    row = make_row(reference_range="1.2.3")

    assert row.validation_metadata["field_confidence"]["reference_range"]["semantic"] <= 0.40


def test_missing_optional_flag_has_minimal_penalty():
    row = make_row(flag=None)

    assert row.validation_metadata["field_confidence"]["flag"]["semantic"] == 1.0


def test_missing_result_has_major_penalty():
    row = make_row(result_value=None)

    assert row.validation_metadata["row_quality"]["grade"] in {"poor", "unusable"}
    assert row.validation_metadata["row_quality"]["review_priority"] >= 80


def test_rtl_visual_140_greater_normalizes_to_less_than_range():
    parsed = parse_reference_range("140>", direction="rtl")

    assert parsed["normalized_text"] == "< 140"
    assert parsed["parsed"]["comparator"] == "<"
    assert "rtl_comparator_normalized" in parsed["warnings"]


def test_rtl_comparator_raw_text_is_preserved():
    parsed = parse_reference_range("140>", direction="rtl")

    assert parsed["raw"] == "140>"


def test_ltr_context_does_not_reverse_comparator():
    parsed = parse_reference_range("140>", direction="ltr")

    assert parsed["status"] == "invalid"
    assert "rtl_comparator_normalized" not in parsed["warnings"]


def test_ambiguous_comparison_remains_unchanged():
    normalized = normalize_rtl_comparator("10<20", field_name="reference_range", direction="rtl")

    assert normalized["changed"] is False


def test_60_less_safely_normalizes_to_greater_than_in_rtl():
    parsed = parse_result_value("60<", direction="rtl")

    assert parsed["normalized_text"] == ">60"
    assert parsed["parsed"]["comparator"] == ">"


def test_complete_exact_row_grades_excellent_or_good():
    row = make_row(confidence=0.99)

    assert row.validation_metadata["row_quality"]["grade"] in {"excellent", "good"}
    assert row.validation_metadata["row_quality"]["review_priority"] <= 25


def test_minor_optional_warning_grades_good_or_better():
    row = make_row(reference_range=None)

    assert row.validation_metadata["row_quality"]["grade"] in {"excellent", "good", "fair"}


def test_fuzzy_name_grades_fair_or_needs_review():
    row = make_row(test_name="Hemoglobn", normalization_status="fuzzy_safe")

    assert row.validation_metadata["row_quality"]["grade"] in {"fair", "poor", "good"}
    assert row.validation_metadata["row_quality"]["review_required"] is True


def test_critical_structural_conflict_rejects_row_recommendation():
    row = make_row(review_status="rejected")

    assert row.validation_metadata["row_quality"]["recommended_review_status"] == "rejected"


def test_page_of_excellent_rows_grades_excellent_or_good():
    row = rows_to_json([make_row(confidence=0.99)])[0]
    page_quality = build_page_quality({"status": "success", "rows": [row]})

    assert page_quality["grade"] in {"excellent", "good"}


def test_mixed_review_rows_lower_page_grade():
    rows = rows_to_json([make_row(confidence=0.99), make_row(result_value=None)])[0:2]
    page_quality = build_page_quality({"status": "success", "rows": rows})

    assert page_quality["review_required"] is True
    assert "high_review_row_ratio" in [item["code"] for item in page_quality["reasons"]]


def test_failed_page_grades_failed_state():
    page_quality = build_page_quality({"status": "failed", "rows": []})

    assert page_quality["state"] == "failed"
    assert page_quality["grade"] == "unusable"


def test_correctly_empty_page_is_not_failed():
    page_quality = build_page_quality({"status": "skipped_empty", "rows": []})

    assert page_quality["state"] == "not_applicable"
    assert page_quality["review_required"] is False


def test_missing_header_partial_page_triggers_penalty():
    page_quality = build_page_quality({"status": "partial", "rows": rows_to_json([make_row()])})

    assert page_quality["review_required"] is True
    assert "page_partial" in [item["code"] for item in page_quality["reasons"]]


def test_all_good_single_page_document_grades_good_or_better():
    row = rows_to_json([make_row(confidence=0.99)])[0]
    page = {"status": "success", "rows": [row]}
    page["page_quality"] = build_page_quality(page)
    result = {"document_status": "success", "page_count": 1, "failed_page_count": 0, "pages": [page], "rows": [row]}

    assert build_document_quality(result)["grade"] in {"excellent", "good"}


def test_failed_page_forces_document_review():
    row = rows_to_json([make_row()])[0]
    page = {"status": "failed", "rows": [], "page_quality": build_page_quality({"status": "failed", "rows": []})}
    result = {"document_status": "partial", "page_count": 2, "failed_page_count": 1, "pages": [page], "rows": [row]}
    quality = build_document_quality(result)

    assert quality["review_required"] is True
    assert quality["grade"] in {"fair", "poor", "unusable"}


def test_no_row_medical_document_gets_critical_reason():
    quality = build_document_quality({"document_status": "success", "page_count": 1, "failed_page_count": 0, "pages": [], "rows": []})

    assert quality["score"] == 0.0
    assert "document_has_no_rows" in [item["code"] for item in quality["reasons"]]


def test_review_queue_orders_critical_before_medium_and_ties_by_page():
    critical = rows_to_json([make_row(result_value=None)])[0]
    critical["page_number"] = 2
    medium = rows_to_json([make_row(unit=None)])[0]
    medium["page_number"] = 1
    result = {"rows": [medium, critical], "pages": [], "document_quality": {"review_required": False}}

    queue = build_review_queue(result)

    assert queue[0]["row_id"] == critical["row_id"]
    assert [item["rank"] for item in queue] == list(range(1, len(queue) + 1))


def test_review_queue_is_deterministic_across_runs():
    row = rows_to_json([make_row(result_value=None)])[0]
    result = {"rows": [row], "pages": [], "document_quality": {"review_required": False}}

    assert build_review_queue(result) == build_review_queue(result)


def test_native_exact_row_may_score_excellent():
    row = make_row(source_type="pdf_native_text", confidence=None)

    assert row.validation_metadata["field_confidence"]["result_value"]["source"] is None
    assert row.validation_metadata["field_confidence"]["result_value"]["availability"] == "source_not_applicable"
    assert row.validation_metadata["row_quality"]["grade"] in {"excellent", "good"}


def test_malformed_native_row_may_score_poor():
    row = make_row(result_value="SRNN", source_type="pdf_native_text", confidence=None)

    assert row.validation_metadata["row_quality"]["grade"] in {"poor", "unusable", "fair"}
    assert row.validation_metadata["row_quality"]["review_required"] is True


def test_scanned_row_uses_ocr_confidence():
    row = make_row(source_type="ocr_rasterized_pdf", confidence=0.74)

    assert row.validation_metadata["field_confidence"]["result_value"]["availability"] == "available"
    assert row.validation_metadata["field_confidence"]["result_value"]["source"] == 0.74


def test_json_row_includes_quality_and_existing_fields():
    data = rows_to_json([make_row()])[0]

    assert data["raw_text"]
    assert data["validation"]
    assert data["field_confidence"]
    assert data["row_quality"]


def test_pdf_json_can_include_page_quality_and_review_queue():
    row = rows_to_json([make_row()])[0]
    page = {"status": "success", "rows": [row]}
    page["page_quality"] = build_page_quality(page)
    result = {"document_status": "success", "page_count": 1, "failed_page_count": 0, "pages": [page], "rows": [row]}
    result["document_quality"] = build_document_quality(result)
    result["review_queue"] = build_review_queue(result)

    encoded = json.dumps(result, ensure_ascii=False)

    assert "page_quality" in encoded
    assert "review_queue" in encoded


def test_html_contains_quality_review_priority_and_reason_codes(tmp_path):
    row = rows_to_json([make_row(result_value=None)])[0]
    result = {"input_path": "x.png", "rows": [row]}
    result["document_quality"] = build_document_quality(result)
    result["review_queue"] = build_review_queue(result)
    html_path = tmp_path / "quality.html"

    full_result_to_html_table(result, html_path)
    html = html_path.read_text(encoding="utf-8")

    assert "Document quality" in html
    assert "priority" in html
    assert "missing_result" in html


def test_html_preserves_rtl_direction_with_quality(tmp_path):
    row = make_row(test_name="الهيموغلوبين", source_type="pdf_native_text", confidence=None)
    row.merge_metadata["text_direction"] = {"direction": "rtl", "line_direction": "rtl", "script": "arabic"}
    data = rows_to_json([row])[0]
    result = {"input_path": "x.pdf", "rows": [data], "document_quality": {"grade": "good", "score": 0.8}, "review_queue": []}
    html_path = tmp_path / "rtl.html"

    full_result_to_html_table(result, html_path)

    assert 'dir="rtl"' in html_path.read_text(encoding="utf-8")


def test_structural_status_is_separate_from_quality_grade():
    result = {"document_status": "success", "page_count": 1, "failed_page_count": 0, "pages": [], "rows": [rows_to_json([make_row(result_value=None)])[0]]}
    quality = build_document_quality(result)

    assert result["document_status"] == "success"
    assert quality["review_required"] is True
