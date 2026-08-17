"""Focused regression coverage for the mixed-script header-localization bug
demonstrated by the cbc_*_degraded.jpg images: a single-word alias like
"test" was matching through an accidental multi-token n-gram (e.g. "Unit
Test /X Reference range") just because the wider phrase happened to contain
the word "test" as a substring, dragging the test_name bbox/center past
result_value's/unit's and triggering a false physical_order_violation.
"""

from core.models import OCRToken
from layout.header_detector import detect_header_columns, find_column_matches_in_line
from layout.line_reconstructor import group_tokens_into_lines


def token(text, x1, x2, cx, cy=26.0, y1=12, y2=40, confidence=0.95):
    return OCRToken(text=text, bbox=[x1, y1, x2, y2], confidence=confidence, cx=cx, cy=cy)


def header_tokens_correct_order():
    """True physical layout: Test /X | Result | Unit | Reference range,
    with "Test /X" a single mixed-script OCR token that scores 0.92 (not
    1.0) against the "test" alias -- the exact condition that let it tie
    with a wider accidental phrase under the old code.
    """
    return [
        token("Test /الفحص", 0, 100, 50),
        token("Result", 300, 400, 350),
        token("Unit", 900, 1000, 950),
        token("Reference", 1200, 1300, 1250),
        token("interval", 1350, 1450, 1400),
    ]


def find_column(columns_or_matches, key):
    if isinstance(columns_or_matches, dict):
        return columns_or_matches[key]
    for item in columns_or_matches:
        item_key = item["column_key"] if isinstance(item, dict) else item.column_key
        if item_key == key:
            return item
    raise KeyError(key)


def test_test_name_uses_only_the_single_mixed_script_token_bbox():
    # Tokens deliberately handed in an order that does not match physical
    # left-to-right position -- "misleading textual order" -- to prove
    # localization does not depend on input list order.
    tokens = header_tokens_correct_order()
    shuffled = [tokens[2], tokens[4], tokens[0], tokens[3], tokens[1]]
    line = group_tokens_into_lines(shuffled, y_tolerance=18)[0]

    matches = find_column_matches_in_line(line, min_score=0.78, max_ngram=3)
    test_name_match = find_column(matches, "test_name")

    assert test_name_match.matched_text == "Test /الفحص"
    assert test_name_match.bbox == [0, 12, 100, 40]
    assert test_name_match.x_center == 50.0


def test_all_four_columns_have_correct_physical_centers():
    tokens = header_tokens_correct_order()
    line = group_tokens_into_lines(tokens, y_tolerance=18)[0]
    matches = find_column_matches_in_line(line, min_score=0.78, max_ngram=3)

    centers = {m.column_key: m.x_center for m in matches}
    assert centers["test_name"] == 50.0
    assert centers["result_value"] == 350.0
    assert centers["unit"] == 950.0
    assert centers["reference_range"] == 1325.0


def test_header_passes_physical_order_validation():
    tokens = header_tokens_correct_order()
    result = detect_header_columns(tokens=tokens, y_tolerance=18, min_score=0.78)

    assert result["found"] is True
    assert result["columns"]["test_name"]["x_center"] == 50.0
    candidate = result["candidate_lines"][0]
    assert candidate["order_valid"] is True
    assert candidate["rejection_reason"] is None


def test_genuinely_wrong_physical_order_is_still_rejected():
    # Test /X and Result swap TRUE physical positions -- test_name now
    # correctly localizes to its own single token, but that token is
    # genuinely positioned after result_value. The physical-order validator
    # must still reject this; the fix must not weaken it.
    tokens = [
        token("Result", 0, 100, 50),
        token("Test /الفحص", 300, 400, 350),
        token("Unit", 900, 1000, 950),
        token("Reference", 1200, 1300, 1250),
        token("interval", 1350, 1450, 1400),
    ]
    result = detect_header_columns(tokens=tokens, y_tolerance=18, min_score=0.78)

    assert result["found"] is False
    candidate = result["candidate_lines"][0]
    assert candidate["order_valid"] is False
    assert candidate["rejection_reason"] == "physical_order_violation"
    # And the localization itself is still correct -- one token, not a
    # merged span -- confirming the rejection is a genuine order violation,
    # not a symptom of the old wide-span bug reappearing.
    test_name_match = find_column(candidate["matches"], "test_name")
    assert test_name_match["bbox"] == [300, 12, 400, 40]


def test_single_word_alias_cannot_absorb_neighboring_tokens_even_when_wider_ties_exist():
    tokens = header_tokens_correct_order()
    line = group_tokens_into_lines(tokens, y_tolerance=18)[0]
    matches = find_column_matches_in_line(line, min_score=0.78, max_ngram=3)
    test_name_match = find_column(matches, "test_name")

    # The old code's tie-break ("prefer more words") would have picked the
    # 3-token phrase "Test /الفحص Result Unit" (also scores 0.92 for "test"
    # via the same substring shortcut) purely because it is textually
    # longer. Assert that never wins.
    assert test_name_match.matched_text != "Test /الفحص Result Unit"
    assert "Result" not in test_name_match.matched_text
    assert "Unit" not in test_name_match.matched_text


def test_reference_range_still_matches_a_valid_two_token_span():
    tokens = header_tokens_correct_order()
    line = group_tokens_into_lines(tokens, y_tolerance=18)[0]
    matches = find_column_matches_in_line(line, min_score=0.78, max_ngram=3)
    reference_range_match = find_column(matches, "reference_range")

    assert reference_range_match.matched_text == "Reference interval"
    assert reference_range_match.bbox == [1200, 12, 1450, 40]
    assert reference_range_match.score == 1.0
