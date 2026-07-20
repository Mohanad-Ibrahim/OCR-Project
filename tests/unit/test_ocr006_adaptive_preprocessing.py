import pytest

from adaptive_preprocessing import score_candidate, select_best_candidate
from core.models import OCRLine
from layout.multi_row_tokens import (
    apply_multi_row_token_safety,
    estimate_row_height,
    is_multi_row_token,
)
from layout.row_builder import build_table_rows
from postprocessing.row_postprocessor import postprocess_rows


def token(text, x1, y1, x2, y2, confidence=0.92):
    return {
        "text": text,
        "bbox": [x1, y1, x2, y2],
        "confidence": confidence,
        "cx": (x1 + x2) / 2,
        "cy": (y1 + y2) / 2,
        "line_id": 0,
        "token_index": 0,
    }


def candidate(line_index, y_top, y_bottom, result=None, unit=None, reference="13-17"):
    from core.models import TableLineCandidate

    cells = {
        "test_name": "Hemoglobin",
        "result_value": result,
        "unit": unit,
        "reference_range": reference,
        "flag": None,
    }
    cell_tokens = {
        "test_name": [token("Hemoglobin", 10, y_top, 80, y_bottom)],
        "result_value": [token(result, 120, y_top, 150, y_bottom)] if result else [],
        "unit": [token(unit, 220, y_top, 250, y_bottom)] if unit else [],
        "reference_range": [token(reference, 320, y_top, 360, y_bottom)] if reference else [],
        "flag": [],
    }
    for field_tokens in cell_tokens.values():
        for idx, item in enumerate(field_tokens):
            item["line_id"] = line_index
            item["token_index"] = idx
    return TableLineCandidate(
        line_index=line_index,
        page_index=None,
        table_index=None,
        raw_text="Hemoglobin 13-17",
        test_name_raw=cells["test_name"],
        result_value_raw=cells["result_value"],
        reference_range_raw=cells["reference_range"],
        unit_raw=cells["unit"],
        flag_raw=None,
        bounding_box=[0, y_top, 400, y_bottom],
        y_top=y_top,
        y_bottom=y_bottom,
        y_center=(y_top + y_bottom) / 2,
        confidence=0.92,
        source_token_indices=[],
        cells=cells,
        cell_tokens=cell_tokens,
        row_role="data",
        candidate_kind="complete_data_row",
        merge_metadata={"role_warnings": [], "was_consumed_as_continuation": False, "continuation_status": None},
    )


def line(line_id, y_top, y_bottom, cells):
    from core.models import OCRToken

    x_positions = {
        "test_name": (10, 80),
        "result_value": (120, 150),
        "unit": (220, 250),
        "reference_range": (320, 360),
    }
    tokens = []
    parts = []
    for field, text in cells:
        x1, x2 = x_positions[field]
        item = OCRToken(
            text=text,
            bbox=[x1, y_top, x2, y_bottom],
            confidence=0.92,
            cx=(x1 + x2) / 2,
            cy=(y_top + y_bottom) / 2,
        )
        tokens.append(item)
        parts.append(text)
    return OCRLine(
        line_id=line_id,
        text=" ".join(parts),
        tokens=tokens,
        bbox=[0, y_top, 400, y_bottom],
        avg_confidence=0.92,
        cy=(y_top + y_bottom) / 2,
    )


def detection_result(lines):
    return {
        "found": True,
        "header_line": {"line_id": 0, "cy": 0, "text": "Test Result Unit Range"},
        "lines": [line(0, -10, 0, [("test_name", "Test")])] + lines,
        "columns": {
            "test_name": {"x_min_estimated": 0, "x_max_estimated": 100, "x_center": 50},
            "result_value": {"x_min_estimated": 100, "x_max_estimated": 200, "x_center": 150},
            "unit": {"x_min_estimated": 200, "x_max_estimated": 300, "x_center": 250},
            "reference_range": {"x_min_estimated": 300, "x_max_estimated": 400, "x_center": 350},
            "flag": {"x_min_estimated": 400, "x_max_estimated": None, "x_center": 450},
        },
    }


def scored_candidate(candidate_id, order=0, **overrides):
    candidate = {
        "candidate_id": candidate_id,
        "candidate_order": order,
        "enabled": True,
        "header_detected": True,
        "structured_row_count": 1,
        "parseable_result_count": 1,
        "valid_range_count": 1,
        "plausible_unit_count": 1,
        "needs_review_row_count": 0,
        "rejected_row_count": 0,
        "multi_row_token_count": 0,
        "critical_confidence_field_count": 0,
        "malformed_field_count": 0,
        "field_alignment_warning_count": 0,
    }
    candidate.update(overrides)
    return score_candidate(candidate)


def test_normal_token_fits_one_row():
    candidates = [candidate(1, 5, 15), candidate(2, 25, 35)]
    detected, evidence = is_multi_row_token(token("12", 120, 5, 150, 15), candidates)

    assert detected is False
    assert evidence["row_overlap_count"] == 1


def test_tall_token_intersects_two_rows():
    candidates = [candidate(1, 5, 15), candidate(2, 25, 35)]
    detected, evidence = is_multi_row_token(token("12", 120, 5, 150, 35), candidates)

    assert detected is True
    assert evidence["intersected_line_indices"] == [1, 2]


def test_tall_token_intersects_three_or_more_rows():
    candidates = [candidate(1, 5, 15), candidate(2, 25, 35), candidate(3, 45, 55)]
    detected, evidence = is_multi_row_token(token("12", 120, 5, 150, 55), candidates)

    assert detected is True
    assert evidence["row_overlap_count"] == 3


def test_srnn_like_bbox_is_multi_row():
    candidates = [candidate(1, 5, 15), candidate(2, 25, 35)]
    detected, evidence = is_multi_row_token(token("SRNN", 120, 5, 150, 35), candidates)

    assert detected is True
    assert evidence["text"] == "SRNN"


def test_numeric_only_tall_unit_token_is_multi_row():
    candidates = [candidate(1, 5, 15), candidate(2, 25, 35)]
    detected, evidence = is_multi_row_token(token("8", 220, 5, 250, 35), candidates)

    assert detected is True
    assert evidence["row_overlap_count"] == 2


def test_robust_row_height_estimate_ignores_outliers():
    candidates = [candidate(1, 5, 15), candidate(2, 25, 35), candidate(3, 45, 95)]

    assert estimate_row_height(candidates) == 10.0


def test_token_near_row_boundary_is_not_falsely_classified():
    candidates = [candidate(1, 5, 15), candidate(2, 25, 35)]
    detected, evidence = is_multi_row_token(token("12", 120, 14, 150, 24), candidates)

    assert detected is False
    assert evidence["row_overlap_count"] == 0


def test_multi_row_result_token_not_assigned_to_one_row():
    rows = build_table_rows(detection_result([
        line(1, 5, 15, [("test_name", "Hemoglobin"), ("result_value", "62"), ("reference_range", "13-17")]),
        line(2, 25, 35, [("test_name", "Platelets"), ("reference_range", "150-450")]),
    ]))
    assert rows[0].cells["result_value"] == "62"

    rows = build_table_rows(detection_result([
        line(1, 5, 35, [("test_name", "Hemoglobin"), ("result_value", "62"), ("reference_range", "13-17")]),
        line(2, 25, 35, [("test_name", "Platelets"), ("reference_range", "150-450")]),
    ]))

    assert rows[0].cells["result_value"] is None


def test_multi_row_unit_token_not_assigned_to_one_row():
    rows = build_table_rows(detection_result([
        line(1, 5, 35, [("test_name", "Hemoglobin"), ("unit", "8"), ("reference_range", "13-17")]),
        line(2, 25, 35, [("test_name", "Platelets"), ("reference_range", "150-450")]),
    ]))

    assert rows[0].cells["unit"] is None


def test_raw_token_remains_source_evidence():
    candidates = [candidate(1, 5, 15, result="62"), candidate(2, 25, 35)]
    candidates[0].cell_tokens["result_value"][0]["bbox"] = [120, 5, 150, 35]
    apply_multi_row_token_safety(candidates)

    evidence = candidates[0].merge_metadata["multi_row_evidence"][0]
    assert evidence["text"] == "62"
    assert evidence["assignment_status"] == "unassigned_multi_row_evidence"


def test_affected_rows_get_field_alignment_suspected():
    processed, _ = postprocess_rows(build_table_rows(detection_result([
        line(1, 5, 35, [("test_name", "Hemoglobin"), ("result_value", "62"), ("reference_range", "13-17")]),
        line(2, 25, 35, [("test_name", "Platelets"), ("reference_range", "150-450")]),
    ])))

    assert "field_alignment_suspected" in processed[0].validation_metadata["validation_warnings"]


def test_affected_rows_get_multi_row_token_detected():
    processed, _ = postprocess_rows(build_table_rows(detection_result([
        line(1, 5, 35, [("test_name", "Hemoglobin"), ("result_value", "62"), ("reference_range", "13-17")]),
        line(2, 25, 35, [("test_name", "Platelets"), ("reference_range", "150-450")]),
    ])))

    assert "multi_row_token_detected" in processed[0].validation_metadata["validation_warnings"]


def test_no_value_guessed_from_multi_row_token():
    rows = build_table_rows(detection_result([
        line(1, 5, 35, [("test_name", "Hemoglobin"), ("result_value", "62"), ("reference_range", "13-17")]),
        line(2, 25, 35, [("test_name", "Platelets"), ("reference_range", "150-450")]),
    ]))

    assert rows[0].cells["result_value"] is None


def test_no_token_text_altered_in_evidence():
    candidates = [candidate(1, 5, 15, unit="8"), candidate(2, 25, 35)]
    candidates[0].cell_tokens["unit"][0]["bbox"] = [220, 5, 250, 35]
    apply_multi_row_token_safety(candidates)

    assert candidates[0].merge_metadata["multi_row_evidence"][0]["text"] == "8"


def test_test_name_and_valid_range_missing_result_preserved():
    rows = build_table_rows(detection_result([
        line(1, 5, 15, [("test_name", "Hemoglobin"), ("reference_range", "13-17")]),
    ]))

    assert len(rows) == 1
    assert rows[0].cells["result_value"] is None


def test_test_name_and_plausible_unit_missing_result_preserved():
    rows = build_table_rows(detection_result([
        line(1, 5, 15, [("test_name", "Hemoglobin"), ("unit", "g/dL")]),
    ]))

    assert len(rows) == 1


def test_test_name_and_malformed_range_preserved_needs_review():
    processed, _ = postprocess_rows(build_table_rows(detection_result([
        line(1, 5, 15, [("test_name", "Hemoglobin"), ("reference_range", "1.2.3")]),
    ])))

    assert processed[0].validation_metadata["review_status"] == "needs_review"


def test_heading_only_rejected():
    rows = build_table_rows(detection_result([
        line(1, 5, 15, [("test_name", "DIFFERENTIAL COUNT")]),
    ]))

    assert rows == []


def test_comments_rejected():
    rows = build_table_rows(detection_result([
        line(1, 5, 15, [("test_name", "End of report"), ("reference_range", "13-17")]),
    ]))

    assert rows == []


def test_punctuation_only_rejected():
    processed, metadata = postprocess_rows(build_table_rows(detection_result([
        line(1, 5, 15, [("test_name", "***"), ("reference_range", "13-17")]),
    ])))

    assert processed == []
    assert metadata[0]["rejected"] is True


def test_unknown_row_preserved():
    rows = build_table_rows(detection_result([
        line(1, 5, 15, [("test_name", "NEW BIOMARKER"), ("reference_range", "13-17")]),
    ]))

    assert len(rows) == 1


def test_coherent_structured_candidate_beats_high_confidence_incomplete():
    coherent = scored_candidate("coherent", order=1, structured_row_count=3, parseable_result_count=3)
    incomplete = scored_candidate("incomplete", order=0, structured_row_count=1, parseable_result_count=0)

    assert select_best_candidate([incomplete, coherent])["candidate_id"] == "coherent"


def test_fewer_multi_row_tokens_preferred():
    clean = scored_candidate("clean", order=1, multi_row_token_count=0)
    noisy = scored_candidate("noisy", order=0, multi_row_token_count=2)

    assert select_best_candidate([noisy, clean])["candidate_id"] == "clean"


def test_more_parseable_results_preferred():
    better = scored_candidate("better", order=1, parseable_result_count=4)
    worse = scored_candidate("worse", order=0, parseable_result_count=1)

    assert select_best_candidate([worse, better])["candidate_id"] == "better"


def test_fewer_malformed_fields_preferred():
    clean = scored_candidate("clean", order=1, malformed_field_count=0)
    malformed = scored_candidate("malformed", order=0, malformed_field_count=2)

    assert select_best_candidate([malformed, clean])["candidate_id"] == "clean"


def test_deterministic_tie_break_order():
    first = scored_candidate("first", order=0)
    second = scored_candidate("second", order=1)

    assert select_best_candidate([second, first])["candidate_id"] == "first"


def test_failed_candidate_excluded():
    failed = score_candidate({"candidate_id": "failed", "candidate_order": 0, "enabled": False, "error": "boom"})
    good = scored_candidate("good", order=1)

    assert select_best_candidate([failed, good])["candidate_id"] == "good"


def test_all_failed_explicit_failure():
    failed = score_candidate({"candidate_id": "failed", "candidate_order": 0, "enabled": False, "error": "boom"})

    with pytest.raises(RuntimeError, match="no candidate completed successfully"):
        select_best_candidate([failed])
