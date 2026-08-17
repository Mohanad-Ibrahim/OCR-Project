import pytest

from core.models import OCRLine, OCRToken
from layout.anchored_rows import (
    ONE_ROW_SHIFT_REJECT_RATIO,
    build_row_bands,
    collect_structured_tokens,
    create_row_anchors,
    enforce_monotonic_field_order,
    estimate_column_alignment,
)
from layout.row_builder import build_line_candidate, build_table_rows


def token(text, x1, y1, x2, y2, confidence=0.94):
    return OCRToken(
        text=text,
        bbox=[x1, y1, x2, y2],
        confidence=confidence,
        cx=(x1 + x2) / 2,
        cy=(y1 + y2) / 2,
    )


def make_line(line_id, parts):
    tokens = [token(*part) for part in parts]
    return OCRLine(
        line_id=line_id,
        text=" ".join(item.text for item in tokens),
        tokens=tokens,
        bbox=[
            min(item.bbox[0] for item in tokens),
            min(item.bbox[1] for item in tokens),
            max(item.bbox[2] for item in tokens),
            max(item.bbox[3] for item in tokens),
        ],
        avg_confidence=sum(item.confidence for item in tokens) / len(tokens),
        cy=sum(item.cy for item in tokens) / len(tokens),
    )


def columns():
    return {
        "test_name": {"x_center": 100, "x_min_estimated": 0, "x_max_estimated": 220},
        "result_value": {"x_center": 280, "x_min_estimated": 220, "x_max_estimated": 360},
        "reference_range": {"x_center": 460, "x_min_estimated": 360, "x_max_estimated": 560},
        "unit": {"x_center": 620, "x_min_estimated": 560, "x_max_estimated": 700},
        "flag": {"x_center": 760, "x_min_estimated": 700, "x_max_estimated": None},
    }


def detection(lines):
    return {
        "found": True,
        "columns": columns(),
        "header_line": {"line_id": 0, "cy": 10, "text": "Test Result Range Unit", "bbox": [0, 0, 700, 20]},
        "lines": [make_line(0, [("Test", 40, 0, 80, 20), ("Result", 245, 0, 310, 20)])] + lines,
    }


def anchor_line(line_id, name, y):
    return make_line(line_id, [(name, 40, y - 6, 190, y + 6)])


def field_line(line_id, y, *, reference=None):
    parts = []
    if reference is not None:
        parts.append((reference, 390, y - 6, 520, y + 6))
    return make_line(line_id, parts)


def alignment_for_offset(offset: float, spacing: float = 50.0):
    lines = []
    line_id = 1
    y = 100.0
    for name in ["A", "B", "C", "D", "E"]:
        lines.append(anchor_line(line_id, name, y))
        line_id += 1
        lines.append(field_line(line_id, y + offset, reference=f"{int(y)}-{int(y) + 1}"))
        line_id += 1
        y += spacing

    candidates = [build_line_candidate(item, columns()) for item in lines]
    anchors = build_row_bands(create_row_anchors(candidates))
    structured_tokens, _ = collect_structured_tokens(candidates)
    return estimate_column_alignment(anchors, structured_tokens)


def test_offset_at_reject_ratio_is_rejected():
    # 0.6 * 50 = 30, comfortably past ONE_ROW_SHIFT_REJECT_RATIO (0.55) and
    # also past the old acceptance ceiling's practical range used by the
    # production bug reports (en_p03 / en_p06_top style shifts).
    alignment = alignment_for_offset(30.0, spacing=50.0)

    assert alignment["reference_range"]["estimated_offset_y"] == 0.0
    assert alignment["reference_range"]["fallback_used"] is True
    assert alignment["reference_range"]["suspected_one_row_shift"] is True
    assert alignment["reference_range"]["rejected_offset_y"] == 30.0


def test_offset_previously_accepted_by_old_ceiling_is_now_rejected():
    # The old acceptance window went up to 0.72 * spacing. 36 / 50 = 0.72 was
    # legal under the old rule and is exactly the shape of the reported
    # regression (near-full-row offsets silently calibrated and applied).
    alignment = alignment_for_offset(36.0, spacing=50.0)

    assert alignment["reference_range"]["suspected_one_row_shift"] is True
    assert alignment["reference_range"]["estimated_offset_y"] == 0.0


def test_flag_shift_ratio_from_en_p03_regression_is_rejected():
    # Reproduces the exact offset ratio (0.532) measured on the en_p03
    # production image's flag column, which the original 0.55 threshold
    # missed. Locks in the tightened 0.50 threshold against regression.
    alignment = alignment_for_offset(53.2, spacing=100.0)

    assert alignment["reference_range"]["suspected_one_row_shift"] is True
    assert alignment["reference_range"]["estimated_offset_y"] == 0.0


def test_legitimate_cbc03_fixture_offset_ratio_still_calibrates():
    # Reproduces the exact offset ratio (0.468) from the passing
    # cbc03_shifted_rows fixture in test_ocr0062_column_alignment.py, which
    # must remain a legitimate calibration and must not be rejected.
    alignment = alignment_for_offset(46.8, spacing=100.0)

    assert alignment["reference_range"]["suspected_one_row_shift"] is False
    assert alignment["reference_range"]["estimated_offset_y"] == 46.8


def test_offset_below_reject_threshold_still_calibrates():
    alignment = alignment_for_offset(20.0, spacing=50.0)

    assert alignment["reference_range"]["estimated_offset_y"] == 20.0
    assert alignment["reference_range"]["suspected_one_row_shift"] is False
    assert alignment["reference_range"]["fallback_used"] is False


def test_reject_ratio_boundary_is_exact():
    spacing = 100.0
    threshold = spacing * ONE_ROW_SHIFT_REJECT_RATIO

    accepted = alignment_for_offset(threshold - 1.0, spacing=spacing)
    rejected = alignment_for_offset(threshold + 1.0, spacing=spacing)

    assert accepted["reference_range"]["suspected_one_row_shift"] is False
    assert rejected["reference_range"]["suspected_one_row_shift"] is True


def make_provisional(field_name, cy, anchor_order):
    return {
        "field_name": field_name,
        "token": {"cy": cy},
        "anchor": {"anchor_order": anchor_order, "anchor_id": f"anchor_{anchor_order:03d}"},
        "diagnostic": {"assignment_status": "trusted", "rejection_reason": None},
        "rejected": False,
    }


def test_monotonic_order_violation_is_rejected():
    items = [
        make_provisional("reference_range", cy=100.0, anchor_order=2),
        make_provisional("reference_range", cy=110.0, anchor_order=0),
    ]
    enforce_monotonic_field_order(items)

    early_cy_item, later_cy_item = items
    assert early_cy_item["rejected"] is False
    assert later_cy_item["rejected"] is True
    assert later_cy_item["diagnostic"]["assignment_status"] == "rejected"
    assert later_cy_item["diagnostic"]["rejection_reason"] == "monotonic_order_violation"


def test_monotonic_order_is_preserved_when_already_consistent():
    items = [
        make_provisional("unit", cy=100.0, anchor_order=0),
        make_provisional("unit", cy=150.0, anchor_order=1),
        make_provisional("unit", cy=200.0, anchor_order=2),
    ]
    enforce_monotonic_field_order(items)

    assert all(item["rejected"] is False for item in items)


def test_monotonic_check_is_isolated_per_field():
    items = [
        make_provisional("unit", cy=100.0, anchor_order=2),
        make_provisional("reference_range", cy=110.0, anchor_order=0),
    ]
    enforce_monotonic_field_order(items)

    assert all(item["rejected"] is False for item in items)


def test_row_alignment_summary_reports_monotonic_violation_count():
    source = detection([
        anchor_line(1, "A", 100),
        field_line(2, 116, reference="1-2"),
        anchor_line(3, "B", 150),
        field_line(4, 166, reference="2-3"),
    ])
    build_table_rows(source)

    summary = source["row_reconstruction"]["row_alignment_summary"]
    assert "monotonic_violation_count" in summary
    assert summary["monotonic_violation_count"] == 0


def test_suspected_one_row_shift_is_exposed_in_row_alignment_summary():
    lines = []
    line_id = 1
    y = 100.0
    for name in ["A", "B", "C", "D", "E"]:
        lines.append(anchor_line(line_id, name, y))
        line_id += 1
        lines.append(field_line(line_id, y + 30.0, reference=f"{int(y)}-{int(y) + 1}"))
        line_id += 1
        y += 50.0

    source = detection(lines)
    build_table_rows(source)

    summary = source["row_reconstruction"]["row_alignment_summary"]
    assert summary["column_alignment"]["reference_range"]["suspected_one_row_shift"] is True
    assert summary["column_alignment"]["reference_range"]["estimated_offset_y"] == 0.0
