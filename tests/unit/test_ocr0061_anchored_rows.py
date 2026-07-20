import pytest

from core.models import OCRLine, OCRToken
from layout.anchored_rows import (
    best_anchor_for_token,
    build_row_bands,
    create_row_anchors,
    meaningful_anchor_candidate,
    robust_median_spacing,
    vertical_overlap_ratio,
)
from layout.row_builder import build_line_candidate, build_table_rows
from postprocessing.row_postprocessor import postprocess_rows


def token(text, x1, y1, x2, y2, confidence=0.94):
    return OCRToken(
        text=text,
        bbox=[x1, y1, x2, y2],
        confidence=confidence,
        cx=(x1 + x2) / 2,
        cy=(y1 + y2) / 2,
    )


def line(line_id, parts):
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
        "lines": [line(0, [("Test", 40, 0, 80, 20), ("Result", 245, 0, 310, 20)])] + lines,
    }


def row_line(line_id, name, y, result=None, reference=None, unit=None):
    parts = [(name, 40, y - 6, 190, y + 6)]
    if result is not None:
        parts.append((result, 245, y - 6, 315, y + 6))
    if reference is not None:
        parts.append((reference, 390, y - 6, 520, y + 6))
    if unit is not None:
        parts.append((unit, 590, y - 6, 670, y + 6))
    return line(line_id, parts)


def field_only_line(line_id, y, *, result=None, reference=None, unit=None):
    parts = []
    if result is not None:
        parts.append((result, 245, y - 6, 315, y + 6))
    if reference is not None:
        parts.append((reference, 390, y - 6, 520, y + 6))
    if unit is not None:
        parts.append((unit, 590, y - 6, 670, y + 6))
    return line(line_id, parts)


def tall_result_line(line_id, text, y_top, y_bottom):
    return line(line_id, [(text, 245, y_top, 315, y_bottom)])


def anchored_candidates(names):
    return [build_line_candidate(row_line(index + 1, name, y), columns()) for index, (name, y) in enumerate(names)]


def rows_by_raw_name(rows):
    return {row.cells["test_name"]: row for row in rows}


def processed_by_raw_name(rows):
    processed, _ = postprocess_rows(rows)
    return {row.validation_metadata["raw_test_name"]: row for row in processed}


def test_each_meaningful_name_creates_stable_anchor():
    candidates = anchored_candidates([("Eosinophils", 425), ("Monocytes", 473), ("Basophils", 501)])
    anchors = create_row_anchors(candidates)

    assert [anchor["test_name_raw"] for anchor in anchors] == ["Eosinophils", "Monocytes", "Basophils"]
    assert all(meaningful_anchor_candidate(anchor["candidate"]) for anchor in anchors)


def test_anchor_order_follows_vertical_geometry():
    candidates = anchored_candidates([("Basophils", 501), ("Eosinophils", 425), ("Monocytes", 473)])

    assert [anchor["test_name_raw"] for anchor in create_row_anchors(candidates)] == ["Eosinophils", "Monocytes", "Basophils"]


def test_row_bands_use_neighboring_midpoints():
    anchors = build_row_bands(create_row_anchors(anchored_candidates([("A", 100), ("B", 140), ("C", 180)])))

    assert anchors[1]["row_band"]["top"] == pytest.approx(120 - 3.2)
    assert anchors[1]["row_band"]["bottom"] == pytest.approx(160 + 3.2)


def test_first_row_boundary_uses_robust_spacing():
    anchors = build_row_bands(create_row_anchors(anchored_candidates([("A", 100), ("B", 140), ("C", 180)])))

    assert anchors[0]["row_band"]["top"] == pytest.approx(80 - 3.2)


def test_last_row_boundary_uses_robust_spacing():
    anchors = build_row_bands(create_row_anchors(anchored_candidates([("A", 100), ("B", 140), ("C", 180)])))

    assert anchors[-1]["row_band"]["bottom"] == pytest.approx(200 + 3.2)


def test_uneven_spacing_does_not_collapse_rows():
    anchors = build_row_bands(create_row_anchors(anchored_candidates([("A", 100), ("B", 133), ("C", 211)])))

    assert all(anchor["row_band"]["bottom"] > anchor["row_band"]["top"] for anchor in anchors)


def test_large_outlier_spacing_does_not_corrupt_median_estimation():
    assert robust_median_spacing([100, 140, 180, 500], fallback=40) == 40.0


def test_result_token_goes_to_correct_anchored_row():
    rows = build_table_rows(detection([
        row_line(1, "Eosinophils", 425),
        row_line(2, "Monocytes", 473),
        field_only_line(3, 473, result="03"),
    ]))

    assert rows_by_raw_name(rows)["Monocytes"].cells["result_value"] == "03"


def test_unit_token_goes_to_correct_anchored_row():
    rows = build_table_rows(detection([
        row_line(1, "MCV", 596),
        field_only_line(2, 596, unit="fL"),
    ]))

    assert rows_by_raw_name(rows)["MCV"].cells["unit"] == "fL"


def test_range_token_goes_to_correct_anchored_row():
    rows = build_table_rows(detection([
        row_line(1, "MCH", 642),
        field_only_line(2, 642, reference="28-32"),
    ]))

    assert rows_by_raw_name(rows)["MCH"].cells["reference_range"] == "28-32"


def test_each_token_is_trusted_by_at_most_one_row():
    rows = build_table_rows(detection([
        row_line(1, "A", 100),
        row_line(2, "B", 140),
        field_only_line(3, 140, result="7"),
    ]))
    assigned = [row.cells["result_value"] for row in rows if row.cells.get("result_value")]

    assert assigned == ["7"]


def test_nearest_center_tie_is_deterministic():
    anchors = build_row_bands(create_row_anchors(anchored_candidates([("A", 100), ("B", 140)])))
    chosen = best_anchor_for_token({"text": "7", "bbox": [245, 114, 315, 126], "cy": 120, "cx": 280}, anchors)

    assert chosen["test_name_raw"] == "A"


def test_vertical_overlap_preference_beats_list_order():
    anchors = build_row_bands(create_row_anchors(anchored_candidates([("A", 100), ("B", 140)])))
    test_token = {"text": "7", "bbox": [245, 129, 315, 146], "cy": 137.5, "cx": 280}

    assert vertical_overlap_ratio(test_token, anchors[1]["row_band"]) > vertical_overlap_ratio(test_token, anchors[0]["row_band"])
    assert best_anchor_for_token(test_token, anchors)["test_name_raw"] == "B"


def test_two_row_token_is_excluded_from_trusted_fields():
    rows = build_table_rows(detection([
        row_line(1, "Basophils", 501, reference="0-2", unit="%"),
        row_line(2, "Hematocrit", 551, reference="40-50", unit="%"),
        tall_result_line(3, "82", 484, 598),
    ]))

    assert all(row.cells.get("result_value") != "82" for row in rows)


def test_four_row_token_is_excluded_from_trusted_fields():
    rows = build_table_rows(detection([
        row_line(1, "MCV", 596, reference="78-92", unit="fL"),
        row_line(2, "MCH", 642, reference="28-32", unit="Pg"),
        row_line(3, "MCHC", 689, reference="30-36", unit="%"),
        row_line(4, "PLATELETCOUNT", 739, reference="1.5-4.5", unit="lakhs/cumm"),
        tall_result_line(5, "N", 575, 773),
    ]))

    assert all(row.cells.get("result_value") != "N" for row in rows)


def test_multi_row_evidence_attaches_to_all_intersected_anchors():
    rows = build_table_rows(detection([
        row_line(1, "MCV", 596, reference="78-92", unit="fL"),
        row_line(2, "MCH", 642, reference="28-32", unit="Pg"),
        row_line(3, "MCHC", 689, reference="30-36", unit="%"),
        row_line(4, "PLATELETCOUNT", 739, reference="1.5-4.5", unit="lakhs/cumm"),
        tall_result_line(5, "N", 575, 773),
    ]))

    for name in ["MCV", "MCH", "MCHC", "PLATELETCOUNT"]:
        evidence = rows_by_raw_name(rows)[name].merge_metadata["multi_row_evidence"]
        assert any(item["text"] == "N" for item in evidence)


def test_excluding_multi_row_token_does_not_remove_anchors():
    rows = build_table_rows(detection([
        row_line(1, "Basophils", 501, reference="0-2", unit="%"),
        row_line(2, "Hematocrit", 551, reference="40-50", unit="%"),
        tall_result_line(3, "82", 484, 598),
    ]))

    assert set(rows_by_raw_name(rows)) == {"Basophils", "Hematocrit"}


def test_excluding_multi_row_token_does_not_shift_later_tokens():
    rows = build_table_rows(detection([
        row_line(1, "Eosinophils", 425, result="06", reference="1-8"),
        row_line(2, "Monocytes", 473, result="03", reference="1-6"),
        tall_result_line(3, "82", 484, 598),
        row_line(4, "Basophils", 501, reference="0-2", unit="%"),
        row_line(5, "Hematocrit", 551, reference="40-50", unit="%"),
    ]))
    by_name = rows_by_raw_name(rows)

    assert by_name["Eosinophils"].cells["result_value"] == "06"
    assert by_name["Monocytes"].cells["result_value"] == "03"
    assert by_name["Basophils"].cells["result_value"] is None
    assert by_name["Hematocrit"].cells["result_value"] is None


def test_raw_multi_row_text_is_preserved():
    rows = build_table_rows(detection([
        row_line(1, "Basophils", 501, reference="0-2", unit="%"),
        row_line(2, "Hematocrit", 551, reference="40-50", unit="%"),
        tall_result_line(3, "82", 484, 598),
    ]))

    evidence = rows_by_raw_name(rows)["Hematocrit"].merge_metadata["multi_row_evidence"]
    assert any(item["text"] == "82" for item in evidence)


def test_affected_rows_become_needs_review():
    rows = build_table_rows(detection([
        row_line(1, "Basophils", 501, reference="0-2", unit="%"),
        row_line(2, "Hematocrit", 551, reference="40-50", unit="%"),
        tall_result_line(3, "82", 484, 598),
    ]))
    processed = processed_by_raw_name(rows)

    assert processed["Basophils"].validation_metadata["review_status"] == "needs_review"
    assert processed["Hematocrit"].validation_metadata["review_status"] == "needs_review"


@pytest.mark.parametrize(
    ("name", "reference", "unit"),
    [
        ("MCV", "78-92", "fL"),
        ("MCH", "28-32", None),
        ("MCHC", None, "%"),
    ],
)
def test_partial_rows_with_supporting_fields_survive(name, reference, unit):
    rows = build_table_rows(detection([row_line(1, name, 596, reference=reference, unit=unit)]))
    processed = processed_by_raw_name(rows)

    assert name in processed
    assert processed[name].validation_metadata["review_status"] == "needs_review"


def test_name_plus_multi_row_evidence_survives():
    rows = build_table_rows(detection([
        row_line(1, "MCV", 596),
        row_line(2, "MCH", 642),
        tall_result_line(3, "N", 575, 660),
    ]))

    assert set(rows_by_raw_name(rows)) == {"MCV", "MCH"}


def test_known_partial_row_remains_structured():
    rows = build_table_rows(detection([row_line(1, "Hematocrit", 551, reference="40-50", unit="%")]))
    processed = processed_by_raw_name(rows)

    assert processed["Hematocrit"].cells["test_name"] == "Hematocrit"


def test_unresolved_partial_row_remains_structured():
    rows = build_table_rows(detection([row_line(1, "UNKNOWN ANCHOR", 551, reference="40-50", unit="custom/unit")]))
    processed = processed_by_raw_name(rows)

    assert "UNKNOWN ANCHOR" in processed
    assert processed["UNKNOWN ANCHOR"].validation_metadata["normalization_status"] == "unresolved"


@pytest.mark.parametrize("text", ["DIFFERENTIAL COUNT", "Comments", "***"])
def test_heading_comment_and_punctuation_rows_remain_rejected(text):
    processed, metadata = postprocess_rows(build_table_rows(detection([row_line(1, text, 100, reference="1-2")])))

    assert processed == []
    assert metadata[0]["rejected"] is True


def cbc03_style_rows():
    return build_table_rows(detection([
        row_line(1, "Eosinophils", 425, result="06", reference="1-8", unit="%"),
        row_line(2, "Monocytes", 473, result="03", reference="1-6", unit="%"),
        tall_result_line(3, "82", 484, 598),
        row_line(4, "Basophils", 501, reference="0-2", unit="%"),
        row_line(5, "Hematocrit", 551, reference="40-50", unit="%"),
        row_line(6, "MCV", 596, reference="78-92", unit="fL"),
        row_line(7, "MCH", 642, reference="28-32", unit="Pg"),
        row_line(8, "MCHC", 689, reference="30-36", unit="%"),
        row_line(9, "PLATELETCOUNT", 739, reference="1.5-4.5", unit="lakhs/cumm"),
        tall_result_line(10, "N", 575, 773),
    ]))


def test_cbc03_eosinophils_and_monocytes_retain_values():
    by_name = rows_by_raw_name(cbc03_style_rows())

    assert by_name["Eosinophils"].cells["result_value"] == "06"
    assert by_name["Eosinophils"].cells["reference_range"] == "1-8"
    assert by_name["Monocytes"].cells["result_value"] == "03"
    assert by_name["Monocytes"].cells["reference_range"] == "1-6"


def test_cbc03_lower_rows_remain_independent_partials():
    by_name = rows_by_raw_name(cbc03_style_rows())

    for name in ["Basophils", "Hematocrit", "MCV", "MCH", "MCHC", "PLATELETCOUNT"]:
        assert name in by_name
        assert by_name[name].cells["result_value"] is None


def test_cbc03_multi_row_tokens_are_trusted_by_no_row():
    rows = cbc03_style_rows()

    assert all(row.cells.get("result_value") not in {"82", "N"} for row in rows)


def test_cbc03_row_output_order_remains_top_to_bottom():
    rows = cbc03_style_rows()

    assert [row.cells["test_name"] for row in rows] == [
        "Eosinophils",
        "Monocytes",
        "Basophils",
        "Hematocrit",
        "MCV",
        "MCH",
        "MCHC",
        "PLATELETCOUNT",
    ]


def test_alignment_diagnostics_are_exposed_on_rows():
    row = rows_by_raw_name(cbc03_style_rows())["MCV"]

    alignment = row.merge_metadata["alignment"]
    assert alignment["anchor_center_y"] == 596.0
    assert alignment["row_band"]["top"] < 596 < alignment["row_band"]["bottom"]
    assert alignment["status"] == "partial"


def test_row_alignment_summary_is_reported():
    source = detection([
        row_line(1, "MCV", 596, reference="78-92", unit="fL"),
        row_line(2, "MCH", 642, reference="28-32", unit="Pg"),
        tall_result_line(3, "N", 575, 660),
    ])
    build_table_rows(source)

    summary = source["row_reconstruction"]["row_alignment_summary"]
    assert summary["anchor_count"] == 2
    assert summary["partial_row_count"] == 2
    assert summary["multi_row_evidence_count"] == 1


def test_renal_style_complete_rows_remain_unchanged():
    rows = build_table_rows(detection([
        row_line(1, "Albumin", 100, result="3.8", reference="3.5-5.0", unit="g/dL"),
        row_line(2, "Calcium", 140, result="9.4", reference="8.5-10.5", unit="mg/dL"),
    ]))

    assert [(row.cells["test_name"], row.cells["result_value"]) for row in rows] == [("Albumin", "3.8"), ("Calcium", "9.4")]


def test_wbc_and_differential_count_stay_separate():
    rows = build_table_rows(detection([
        row_line(1, "WBCCOUNT", 100, result="18700", reference="4000-10000", unit="cell/cumm"),
        row_line(2, "DIFFERENTIALCOUNT", 140, reference="35-70", unit="%"),
    ]))
    processed, metadata = postprocess_rows(rows)

    assert [row.cells["test_name"] for row in processed] == ["White Blood Cells / Leukocytes"]
    assert any(item["rejected"] for item in metadata)


def test_cbc02_section_heading_and_comments_remain_rejected():
    rows = build_table_rows(detection([
        row_line(1, "DIFFERENTIAL LEUCOCYTE COUNT", 100, reference="1-2"),
        row_line(2, "Comments", 140, reference="1-2"),
        row_line(3, "Absolute Eosinophil Count", 180, result="0.3", reference="0.0-0.5", unit="x1000/cumm"),
    ]))
    processed, metadata = postprocess_rows(rows)

    assert [row.cells["test_name"] for row in processed] == ["Absolute Eosinophil Count"]
    assert sum(1 for item in metadata if item["rejected"]) == 2
