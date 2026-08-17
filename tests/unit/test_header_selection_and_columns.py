from core.models import OCRLine, OCRToken
from layout.header_detector import (
    build_composite_candidates,
    detect_header_columns,
    header_text_similarity,
    is_confident_candidate,
    physical_order_valid,
    resolve_missing_interior_columns,
)
from layout.row_builder import assign_token_to_column, build_line_candidate, build_table_rows
from postprocessing.normalizers import similarity as postprocessing_similarity
from utils.text import text_similarity


def token(text, x1, y1, x2, y2, confidence=0.9):
    return OCRToken(text=text, bbox=[x1, y1, x2, y2], confidence=confidence, cx=(x1 + x2) / 2, cy=(y1 + y2) / 2)


def make_line(line_id, parts, cy=None):
    tokens = [token(*part) for part in parts]
    return OCRLine(
        line_id=line_id,
        text=" ".join(t.text for t in tokens),
        tokens=tokens,
        bbox=[
            min(t.bbox[0] for t in tokens),
            min(t.bbox[1] for t in tokens),
            max(t.bbox[2] for t in tokens),
            max(t.bbox[3] for t in tokens),
        ],
        avg_confidence=sum(t.confidence for t in tokens) / len(tokens),
        cy=cy if cy is not None else sum(t.cy for t in tokens) / len(tokens),
    )


# ---------------------------------------------------------------------------
# Part 1: short-token false matches — isolated to header_text_similarity only
# ---------------------------------------------------------------------------

def test_header_single_char_c_does_not_match_component():
    assert header_text_similarity("c", "component") < 0.78


def test_header_single_char_y_does_not_match_analysis():
    assert header_text_similarity("Y", "analysis") < 0.78


def test_header_result_matches_result_exactly():
    assert header_text_similarity("Result", "result") >= 0.78


def test_header_unit_matches_unit_exactly():
    assert header_text_similarity("Unit", "unit") >= 0.78


def test_header_normal_vs_normal_range_keeps_intended_substring_behavior():
    # Both strings are >= 3 characters, so the length-gated substring
    # shortcut still applies here — this is intended, existing behavior for
    # legitimate multi-character partial header matches, not the bug being
    # fixed (which was specifically 1-2 character tokens).
    assert header_text_similarity("Normal", "normal range") == 0.92


def test_general_text_similarity_is_unmodified_by_the_header_fix():
    # utils.text.text_similarity is the original, general-purpose function.
    # It must retain its pre-existing (ungated) substring-shortcut behavior:
    # a single-character substring still scores 0.92 here, because nothing
    # outside header detection should change as a result of the header fix.
    assert text_similarity("c", "component") == 0.92
    assert text_similarity("Y", "analysis") == 0.92
    assert text_similarity("Result", "result") == 1.0
    assert text_similarity("Normal", "normal range") == 0.92


def test_postprocessing_similarity_is_untouched_and_independent():
    # postprocessing/normalizers.py:similarity is a separate, independent
    # implementation (used for medical test-name matching) that was never
    # importing utils.text.text_similarity in the first place, and is not
    # part of this fix's scope at all. Confirms it still has its own
    # original (ungated) substring behavior, unaffected either way.
    assert postprocessing_similarity("c", "component") == 0.92
    assert postprocessing_similarity("Y", "analysis") == 0.92


# ---------------------------------------------------------------------------
# Part 2: header candidate validation
# ---------------------------------------------------------------------------

def test_body_line_normal_y_272_is_not_a_confident_header():
    result = detect_header_columns(
        [token("Normal", 0, 0, 100, 20), token("Y", 150, 0, 170, 20), token("2.72", 250, 0, 300, 20)],
        y_tolerance=18,
        min_score=0.78,
    )
    assert result["found"] is False


def test_body_line_c_result_is_not_a_confident_header():
    result = detect_header_columns(
        [token("c", 0, 0, 20, 20), token("Result", 100, 0, 200, 20)],
        y_tolerance=18,
        min_score=0.78,
    )
    assert result["found"] is False


def test_two_column_candidate_is_not_confident():
    matches_line = make_line(0, [("Test", 0, 0, 60, 20), ("Result", 100, 0, 200, 20)])
    result = detect_header_columns(matches_line.tokens, y_tolerance=18, min_score=0.78)
    # test_name + result_value only = 2 distinct columns, below the
    # test_name + 2-more minimum for a confident header.
    assert result["found"] is False


def test_full_five_column_english_header_is_confident_and_ordered():
    result = detect_header_columns(
        [
            token("Test", 0, 0, 60, 20),
            token("Result", 200, 0, 300, 20),
            token("Unit", 400, 0, 460, 20),
            token("Reference Range", 600, 0, 780, 20),
            token("Flag", 900, 0, 960, 20),
        ],
        y_tolerance=18,
        min_score=0.78,
    )
    assert result["found"] is True
    assert set(result["columns"]) == {"test_name", "result_value", "unit", "reference_range", "flag"}


def test_scrambled_english_order_is_rejected():
    # unit appears left of test_name, and flag appears before result_value —
    # a genuinely scrambled arrangement that should not be trusted, even
    # though it has 5 alias matches.
    result = detect_header_columns(
        [
            token("Unit", 0, 0, 60, 20),
            token("Test", 150, 0, 210, 20),
            token("Flag", 300, 0, 360, 20),
            token("Result", 450, 0, 550, 20),
            token("Reference Range", 700, 0, 880, 20),
        ],
        y_tolerance=18,
        min_score=0.78,
    )
    assert result["found"] is False


def test_physical_order_valid_treats_unit_and_reference_range_as_interchangeable():
    from core.models import ColumnMatch

    matches = [
        ColumnMatch("flag", "Flag", "flag", 1.0, 50, [0, 0, 10, 10], 0),
        ColumnMatch("unit", "Unit", "unit", 1.0, 150, [0, 0, 10, 10], 0),
        ColumnMatch("reference_range", "Range", "range", 1.0, 300, [0, 0, 10, 10], 0),
        ColumnMatch("result_value", "Result", "result", 1.0, 460, [0, 0, 10, 10], 0),
        ColumnMatch("test_name", "Test", "test", 1.0, 650, [0, 0, 10, 10], 0),
    ]
    assert physical_order_valid(matches, "rtl") is True


def test_is_confident_candidate_requires_test_name_and_two_more():
    from core.models import ColumnMatch

    only_result_and_unit = [
        ColumnMatch("result_value", "Result", "result", 1.0, 0, [0, 0, 1, 1], 0),
        ColumnMatch("unit", "Unit", "unit", 1.0, 100, [0, 0, 1, 1], 0),
    ]
    assert is_confident_candidate(only_result_and_unit) is False

    test_name_plus_two = only_result_and_unit + [
        ColumnMatch("test_name", "Test", "test", 1.0, 200, [0, 0, 1, 1], 0),
    ]
    assert is_confident_candidate(test_name_plus_two) is True


# ---------------------------------------------------------------------------
# Part 3: conservative multi-line composite header recovery
# ---------------------------------------------------------------------------

def test_nearby_split_header_recovers_as_composite():
    # Header split across two adjacent physical lines (perspective-tilt
    # style fragmentation): "Test Result" on one line, "Unit Reference
    # Range Flag" a few pixels below.
    tokens = [
        token("Test", 0, 0, 60, 20),
        token("Result", 200, 0, 300, 20),
        token("Unit", 400, 30, 460, 50),
        token("Reference Range", 600, 30, 780, 50),
        token("Flag", 900, 30, 960, 50),
    ]
    result = detect_header_columns(tokens, y_tolerance=18, min_score=0.78)
    assert result["found"] is True
    assert set(result["columns"]) == {"test_name", "result_value", "unit", "reference_range", "flag"}
    assert result["header_line"]["composite"] is True
    assert len(result["header_line"]["source_line_ids"]) == 2


def test_far_apart_lines_are_not_merged_into_composite():
    single_candidates = [
        {
            "line": make_line(0, [("Test", 0, 0, 60, 20), ("Result", 200, 0, 300, 20)]),
            "matches": [],
            "score": 0,
        },
        {
            "line": make_line(1, [("Unit", 400, 5000, 460, 5020), ("Flag", 900, 5000, 960, 5020)]),
            "matches": [],
            "score": 0,
        },
    ]
    # Populate real matches via detect on each line individually so the
    # helper has genuine ColumnMatch objects to merge/reject.
    from layout.header_detector import find_column_matches_in_line

    single_candidates[0]["matches"] = find_column_matches_in_line(single_candidates[0]["line"])
    single_candidates[1]["matches"] = find_column_matches_in_line(single_candidates[1]["line"])

    composites = build_composite_candidates(single_candidates)
    assert composites == []


def test_conflicting_duplicate_column_blocks_composite_merge():
    from layout.header_detector import find_column_matches_in_line

    line_a = make_line(0, [("Test", 0, 0, 60, 20), ("Result", 200, 0, 300, 20)])
    # Second line re-claims "test_name" at a wildly different x position —
    # a real conflict, not a legitimate continuation of the same header.
    line_b = make_line(1, [("Test", 3000, 10, 3060, 30), ("Unit", 400, 10, 460, 30), ("Flag", 900, 10, 960, 30)])

    candidates = [
        {"line": line_a, "matches": find_column_matches_in_line(line_a), "score": 0},
        {"line": line_b, "matches": find_column_matches_in_line(line_b), "score": 0},
    ]
    composites = build_composite_candidates(candidates)
    assert composites == []


# ---------------------------------------------------------------------------
# Part 4: missing interior column handling
# ---------------------------------------------------------------------------

def test_missing_interior_column_is_inferred_with_four_reliable_columns():
    # Reproduces the real ar_p02 layout: flag, reference_range, unit,
    # test_name detected; result_value missing between unit and test_name,
    # with a gap far larger than the other adjacent gaps.
    tokens = [
        token("الحالة", 353, 0, 404, 20),
        token("المجال المرجعي", 726, 0, 876, 20),
        token("الوحدة", 1250, 0, 1300, 20),
        token("اسم الفحص", 2630, 0, 2730, 20),
    ]
    result = detect_header_columns(tokens, y_tolerance=18, min_score=0.78)
    assert result["found"] is True
    assert "result_value" in result["columns"]
    assert result["columns"]["result_value"]["inferred"] is True
    assert result["columns"]["result_value"]["needs_review"] is True
    # The inferred boundary must sit strictly between unit and test_name,
    # no longer letting unit's boundary reach all the way to test_name.
    unit_max = result["columns"]["unit"]["x_max_estimated"]
    test_name_min = result["columns"]["test_name"]["x_min_estimated"]
    assert unit_max < result["columns"]["result_value"]["x_center"] < test_name_min


def test_numeric_result_token_lands_in_inferred_column_not_unit():
    tokens = [
        token("الحالة", 353, 0, 404, 20),
        token("المجال المرجعي", 726, 0, 876, 20),
        token("الوحدة", 1250, 0, 1300, 20),
        token("اسم الفحص", 2630, 0, 2730, 20),
    ]
    detection = detect_header_columns(tokens, y_tolerance=18, min_score=0.78)
    detection["lines"] = detection["lines"] + [
        make_line(
            99,
            [
                ("طبيعي", 353, 100, 404, 120),
                ("4.5-5.9", 726, 100, 876, 120),
                ("x10^6/uL", 1150, 100, 1300, 120),
                ("2.72", 1900, 100, 1990, 120),
                ("كريات الدم الحمراء", 2500, 100, 2760, 120),
            ],
            cy=110,
        )
    ]
    rows = build_table_rows(detection)
    assert len(rows) == 1
    row = rows[0]
    assert row.cells["result_value"] == "2.72"
    assert "2.72" not in (row.cells.get("unit") or "")


def test_three_columns_with_missing_interior_creates_ambiguous_gap_not_widened_neighbor():
    # Only 3 reliable columns (below the 4-column inference minimum) —
    # must not silently widen unit/flag to cover the missing area, and must
    # not infer either. flag/unit skips reference_range, and unit/test_name
    # skips result_value in canonical order, so both become ambiguous gaps.
    columns = {
        "unit": {"x_center": 1275.0, "bbox": [1200, 0, 1350, 20], "matched_text": "unit", "matched_alias": "unit", "score": 1.0},
        "test_name": {"x_center": 2680.0, "bbox": [2600, 0, 2760, 20], "matched_text": "test", "matched_alias": "test", "score": 1.0},
        "flag": {"x_center": 378.5, "bbox": [350, 0, 410, 20], "matched_text": "flag", "matched_alias": "flag", "score": 1.0},
    }
    augmented, pending_gaps = resolve_missing_interior_columns(columns, "rtl")
    assert len(pending_gaps) == 2
    reasons = {info["reason"] for info in pending_gaps.values()}
    assert reasons == {"insufficient_reliable_columns"}
    betweens = {tuple(info["between"]) for info in pending_gaps.values()}
    assert betweens == {("flag", "unit"), ("unit", "test_name")}
    # Neither missing column was inferred as a real (non-gap) entry.
    assert "reference_range" not in augmented
    assert "result_value" not in augmented


def test_ambiguous_gap_token_is_left_unassigned_not_forced_into_neighbor():
    columns = {
        "unit": {"x_center": 1275.0, "x_min_estimated": 1038.0, "x_max_estimated": 1500.0},
        "test_name": {"x_center": 2680.0, "x_min_estimated": 1900.0, "x_max_estimated": None},
    }
    ambiguous_gaps = [{"between": ["unit", "test_name"], "x_min": 1500.0, "x_max": 1900.0}]

    token_in_gap = token("2.72", 1650, 0, 1750, 20)
    assert assign_token_to_column(token_in_gap, columns, ambiguous_gaps) is None

    token_in_unit = token("mg/dL", 1100, 0, 1200, 20)
    assert assign_token_to_column(token_in_unit, columns, ambiguous_gaps) == "unit"


def test_assign_token_to_column_without_gaps_is_unaffected():
    # Backward-compatibility: calling without ambiguous_gaps behaves exactly
    # as before for a normal, fully-detected column set.
    columns = {
        "test_name": {"x_center": 100, "x_min_estimated": 0, "x_max_estimated": 220},
        "result_value": {"x_center": 280, "x_min_estimated": 220, "x_max_estimated": 360},
    }
    assert assign_token_to_column(token("13.5", 245, 0, 315, 20), columns) == "result_value"
