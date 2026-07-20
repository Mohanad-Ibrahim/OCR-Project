import pytest

from core.models import OCRLine, OCRToken
from layout.anchored_rows import (
    estimate_column_alignment,
    collect_structured_tokens,
    build_row_bands,
    create_row_anchors,
    is_punctuation_noise_token,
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


def field_line(line_id, y, *, result=None, reference=None, unit=None, result_conf=0.94, reference_conf=0.94, unit_conf=0.94):
    parts = []
    if result is not None:
        parts.append((result, 245, y - 6, 315, y + 6, result_conf))
    if reference is not None:
        parts.append((reference, 390, y - 6, 520, y + 6, reference_conf))
    if unit is not None:
        parts.append((unit, 590, y - 6, 670, y + 6, unit_conf))
    return make_line(line_id, parts)


def tall_result_line(line_id, text, y_top, y_bottom):
    return make_line(line_id, [(text, 245, y_top, 315, y_bottom)])


def candidates_for_alignment():
    lines = [
        anchor_line(1, "A", 100),
        field_line(2, 116, result="1", unit="mg/dL"),
        field_line(3, 122, reference="1-2"),
        anchor_line(4, "B", 150),
        field_line(5, 166, result="2", unit="mg/dL"),
        field_line(6, 172, reference="2-3"),
        anchor_line(7, "C", 200),
        field_line(8, 216, result="3", unit="mg/dL"),
        field_line(9, 222, reference="3-4"),
    ]
    candidates = [build_line_candidate(item, columns()) for item in lines]
    anchors = build_row_bands(create_row_anchors(candidates))
    structured_tokens, _ = collect_structured_tokens(candidates)
    return anchors, structured_tokens


def rows_by_name(rows):
    return {row.cells["test_name"]: row for row in rows}


def processed_by_raw_name(rows):
    processed, _ = postprocess_rows(rows)
    return {row.validation_metadata["raw_test_name"]: row for row in processed}


def test_result_offset_estimated_from_complete_rows():
    anchors, structured_tokens = candidates_for_alignment()
    alignment = estimate_column_alignment(anchors, structured_tokens)

    assert alignment["result_value"]["estimated_offset_y"] == 16.0
    assert alignment["result_value"]["fallback_used"] is False


def test_unit_offset_estimated_from_complete_rows():
    anchors, structured_tokens = candidates_for_alignment()
    alignment = estimate_column_alignment(anchors, structured_tokens)

    assert alignment["unit"]["estimated_offset_y"] == 16.0


def test_range_offset_estimated_from_complete_rows():
    anchors, structured_tokens = candidates_for_alignment()
    alignment = estimate_column_alignment(anchors, structured_tokens)

    assert alignment["reference_range"]["estimated_offset_y"] == 22.0


def test_median_offset_ignores_outlier():
    anchors, structured_tokens = candidates_for_alignment()
    structured_tokens.append(("reference_range", {"text": "99-99", "bbox": [390, 350, 520, 362], "cy": 356, "cx": 455, "confidence": 0.95}))
    alignment = estimate_column_alignment(anchors, structured_tokens)

    assert alignment["reference_range"]["estimated_offset_y"] == 22.0


def test_multi_row_token_excluded_from_calibration():
    anchors, structured_tokens = candidates_for_alignment()
    structured_tokens.append(("result_value", {"text": "N", "bbox": [245, 90, 315, 220], "cy": 155, "cx": 280, "confidence": 0.95}))
    alignment = estimate_column_alignment(anchors, structured_tokens)

    assert alignment["result_value"]["estimated_offset_y"] == 16.0


def test_punctuation_noise_excluded_from_calibration():
    anchors, structured_tokens = candidates_for_alignment()
    structured_tokens.append(("result_value", {"text": "-:.", "bbox": [245, 115, 252, 120], "cy": 117.5, "cx": 248, "confidence": 0.2}))
    filtered = [item for item in structured_tokens if not is_punctuation_noise_token(item[1], item[0], 12)]
    alignment = estimate_column_alignment(anchors, filtered)

    assert alignment["result_value"]["estimated_offset_y"] == 16.0


def test_low_confidence_pair_excluded_from_calibration():
    anchors, structured_tokens = candidates_for_alignment()
    structured_tokens.append(("unit", {"text": "x", "bbox": [590, 140, 670, 152], "cy": 146, "cx": 620, "confidence": 0.2}))
    alignment = estimate_column_alignment(anchors, structured_tokens)

    assert alignment["unit"]["estimated_offset_y"] == 16.0


def test_insufficient_evidence_uses_fallback():
    candidates = [build_line_candidate(anchor_line(1, "A", 100), columns())]
    anchors = build_row_bands(create_row_anchors(candidates))
    structured_tokens, _ = collect_structured_tokens(candidates)
    alignment = estimate_column_alignment(anchors, structured_tokens)

    assert alignment["reference_range"]["fallback_used"] is True
    assert alignment["reference_range"]["estimated_offset_y"] == 0.0


def cbc03_shifted_rows():
    return build_table_rows(detection([
        anchor_line(1, "Eosinophils", 425),
        field_line(2, 425, result="06", reference="1-8", unit="%"),
        anchor_line(3, "Monocytes", 473),
        field_line(4, 473, result="03", reference="1-6", unit="%"),
        tall_result_line(5, "82", 484, 598),
        anchor_line(6, "Basophils", 501),
        field_line(7, 522, reference="0-1", unit="%"),
        anchor_line(8, "Hematocrit", 551.5),
        field_line(9, 570, reference="40-50", unit="vol%"),
        anchor_line(10, "MCV", 595.5),
        field_line(11, 619, reference="78-92", unit="fL"),
        anchor_line(12, "MCH", 642),
        field_line(13, 668, reference="28-32", unit="Pg"),
        anchor_line(14, "MCHC", 689),
        field_line(15, 712, reference="30-36", unit="%"),
        anchor_line(16, "PLATELETCOUNT", 738.5),
        field_line(17, 763, reference="1.5-4.5", unit="lakhs/cumm"),
        tall_result_line(18, "N", 575, 773),
    ]))


@pytest.mark.parametrize(
    ("name", "expected_range"),
    [
        ("Basophils", "0-1"),
        ("Hematocrit", "40-50"),
        ("MCV", "78-92"),
        ("MCH", "28-32"),
        ("MCHC", "30-36"),
        ("PLATELETCOUNT", "1.5-4.5"),
    ],
)
def test_shifted_ranges_stay_with_correct_anchors(name, expected_range):
    assert rows_by_name(cbc03_shifted_rows())[name].cells["reference_range"] == expected_range


@pytest.mark.parametrize(
    ("name", "expected_unit"),
    [
        ("MCH", "Pg"),
        ("MCHC", "%"),
        ("PLATELETCOUNT", "lakhs/cumm"),
    ],
)
def test_shifted_units_stay_with_correct_anchors(name, expected_unit):
    assert rows_by_name(cbc03_shifted_rows())[name].cells["unit"] == expected_unit


def test_missing_results_do_not_alter_unit_ownership():
    by_name = rows_by_name(cbc03_shifted_rows())

    assert by_name["Hematocrit"].cells["result_value"] is None
    assert by_name["Hematocrit"].cells["unit"] == "vol%"


def test_missing_results_do_not_alter_range_ownership():
    by_name = rows_by_name(cbc03_shifted_rows())

    assert by_name["MCV"].cells["result_value"] is None
    assert by_name["MCV"].cells["reference_range"] == "78-92"


def test_one_token_has_at_most_one_trusted_owner():
    rows = cbc03_shifted_rows()
    owners = [row.cells["test_name"] for row in rows if row.cells.get("reference_range") == "30-36"]

    assert owners == ["MCHC"]


def test_bottom_row_does_not_absorb_prior_ranges():
    assert rows_by_name(cbc03_shifted_rows())["PLATELETCOUNT"].cells["reference_range"] == "1.5-4.5"


def test_sequential_row_order_does_not_override_geometry():
    rows = build_table_rows(detection([
        anchor_line(1, "Alpha", 100),
        anchor_line(2, "Beta", 140),
        field_line(4, 116, result="1", reference="A-range", unit="u"),
        field_line(5, 156, result="2", reference="B-range", unit="u"),
    ]))

    assert rows_by_name(rows)["Alpha"].cells["reference_range"] == "A-range"
    assert rows_by_name(rows)["Beta"].cells["reference_range"] == "B-range"


def test_multi_token_range_can_concatenate_within_one_row():
    rows = build_table_rows(detection([
        anchor_line(1, "WBCCOUNT", 100),
        make_line(2, [("4000", 390, 116, 430, 128), ("-", 435, 116, 442, 128), ("10000", 448, 116, 500, 128)]),
    ]))

    assert rows_by_name(rows)["WBCCOUNT"].cells["reference_range"] == "4000 - 10000"


def test_neighboring_row_ranges_are_never_concatenated():
    by_name = rows_by_name(cbc03_shifted_rows())

    assert by_name["MCHC"].cells["reference_range"] == "30-36"
    assert by_name["PLATELETCOUNT"].cells["reference_range"] == "1.5-4.5"


def test_platelets_does_not_receive_mchc_range():
    assert rows_by_name(cbc03_shifted_rows())["PLATELETCOUNT"].cells["reference_range"] != "30-36 1.5-4.5"


def test_horizontal_ordering_is_preserved():
    rows = build_table_rows(detection([
        anchor_line(1, "RANGE TEST", 100),
        make_line(2, [("10", 460, 116, 480, 128), ("5", 390, 116, 410, 128)]),
    ]))

    assert rows_by_name(rows)["RANGE TEST"].cells["reference_range"] == "5 10"


def test_duplicate_token_ids_are_deduplicated_safely():
    duplicate = {"text": "7", "bbox": [245, 116, 315, 128], "confidence": 0.9, "cx": 280, "cy": 122, "line_id": 2, "token_index": 0}
    candidates = [build_line_candidate(anchor_line(1, "A", 100), columns())]
    candidates[0].cell_tokens["result_value"] = [duplicate, duplicate]
    structured_tokens, _ = collect_structured_tokens(candidates)

    assert len(structured_tokens) == 1


def test_near_equal_two_row_score_becomes_ambiguous_evidence():
    rows = build_table_rows(detection([
        anchor_line(1, "A", 100),
        anchor_line(2, "B", 140),
        make_line(3, [("7", 245, 114, 315, 126)]),
    ]))

    assert rows[0].merge_metadata["ambiguous_field_evidence"]
    assert rows[1].merge_metadata["ambiguous_field_evidence"]


def test_ambiguous_token_is_trusted_by_neither_row():
    rows = build_table_rows(detection([
        anchor_line(1, "A", 100),
        anchor_line(2, "B", 140),
        make_line(3, [("7", 245, 114, 315, 126)]),
    ]))

    assert all(row.cells.get("result_value") is None for row in rows)


def test_ambiguous_warning_propagates_to_affected_rows():
    processed = processed_by_raw_name(build_table_rows(detection([
        anchor_line(1, "A", 100),
        anchor_line(2, "B", 140),
        make_line(3, [("7", 245, 114, 315, 126)]),
    ])))

    assert "ambiguous_row_assignment" in processed["A"].validation_metadata["validation_warnings"]
    assert "ambiguous_row_assignment" in processed["B"].validation_metadata["validation_warnings"]


def test_ambiguous_token_remains_raw_evidence():
    row = rows_by_name(build_table_rows(detection([
        anchor_line(1, "A", 100),
        anchor_line(2, "B", 140),
        make_line(3, [("7", 245, 114, 315, 126)]),
    ])))["A"]

    assert row.merge_metadata["ambiguous_field_evidence"][0]["text"] == "7"


def test_punctuation_noise_is_excluded_from_rdw_result():
    rows = build_table_rows(detection([
        make_line(1, [("RDW(RED CELL DISTRIBUTION", 40, 94, 190, 106), ("-:.", 245, 94, 260, 106, 0.41), ("12.8", 270, 94, 315, 106)]),
        anchor_line(2, "WIDTH)", 118),
    ]))

    assert rows[0].cells["result_value"] == "12.8"


def test_valid_result_value_remains_after_noise_isolation():
    assert rows_by_name(build_table_rows(detection([
        make_line(1, [("RDW", 40, 94, 190, 106), ("-:.", 245, 94, 260, 106, 0.41), ("12.8", 270, 94, 315, 106)]),
    ])))["RDW"].cells["result_value"] == "12.8"


@pytest.mark.parametrize("text", ["<", ">=", "-", ".", "%"])
def test_medically_meaningful_punctuation_tokens_are_not_noise(text):
    field = "unit" if text == "%" else "result_value"
    assert is_punctuation_noise_token({"text": text, "bbox": [0, 0, 10, 10], "confidence": 0.4}, field, 12) is False


def test_valid_range_dash_remains_valid():
    assert is_punctuation_noise_token({"text": "-", "bbox": [0, 0, 10, 10], "confidence": 0.4}, "reference_range", 12) is False


def test_empty_zero_confidence_token_is_ignored():
    assert is_punctuation_noise_token({"text": "", "bbox": [0, 0, 2, 2], "confidence": 0.0}, "result_value", 12) is True


def test_cbc03_expected_output_all_rows():
    by_name = rows_by_name(cbc03_shifted_rows())

    assert by_name["Eosinophils"].cells == {"test_name": "Eosinophils", "result_value": "06", "reference_range": "1-8", "unit": "%", "flag": None}
    assert by_name["Monocytes"].cells == {"test_name": "Monocytes", "result_value": "03", "reference_range": "1-6", "unit": "%", "flag": None}
    assert by_name["Basophils"].cells == {"test_name": "Basophils", "result_value": None, "reference_range": "0-1", "unit": "%", "flag": None}
    assert by_name["Hematocrit"].cells == {"test_name": "Hematocrit", "result_value": None, "reference_range": "40-50", "unit": "vol%", "flag": None}
    assert by_name["MCV"].cells == {"test_name": "MCV", "result_value": None, "reference_range": "78-92", "unit": "fL", "flag": None}
    assert by_name["MCH"].cells == {"test_name": "MCH", "result_value": None, "reference_range": "28-32", "unit": "Pg", "flag": None}
    assert by_name["MCHC"].cells == {"test_name": "MCHC", "result_value": None, "reference_range": "30-36", "unit": "%", "flag": None}
    assert by_name["PLATELETCOUNT"].cells == {"test_name": "PLATELETCOUNT", "result_value": None, "reference_range": "1.5-4.5", "unit": "lakhs/cumm", "flag": None}


def test_multi_row_82_and_n_remain_untrusted():
    rows = cbc03_shifted_rows()

    assert all(row.cells.get("result_value") not in {"82", "N"} for row in rows)


def test_no_supporting_fields_shift_down_or_merge_across_rows():
    by_name = rows_by_name(cbc03_shifted_rows())

    assert by_name["Basophils"].cells["reference_range"] == "0-1"
    assert by_name["Platelet Count"].cells["reference_range"] if "Platelet Count" in by_name else by_name["PLATELETCOUNT"].cells["reference_range"] == "1.5-4.5"


def test_renal_complete_rows_remain_unchanged():
    rows = build_table_rows(detection([
        anchor_line(1, "Albumin", 100),
        field_line(2, 116, result="3.8", reference="3.5-5.0", unit="g/dL"),
        anchor_line(3, "Calcium", 140),
        field_line(4, 156, result="9.4", reference="8.5-10.5", unit="mg/dL"),
    ]))

    assert [(row.cells["test_name"], row.cells["result_value"], row.cells["reference_range"]) for row in rows] == [
        ("Albumin", "3.8", "3.5-5.0"),
        ("Calcium", "9.4", "8.5-10.5"),
    ]


def test_cbc01_multiline_mchc_and_rdw_merge_unchanged():
    rows = build_table_rows(detection([
        make_line(1, [("MCHC(MEAN CELL HB", 40, 94, 190, 106), ("33.2", 245, 94, 315, 106)]),
        anchor_line(2, "CONCENTRATION)", 118),
        make_line(3, [("RDW(RED CELL DISTRIBUTION", 40, 154, 190, 166), ("12.8", 245, 154, 315, 166)]),
        anchor_line(4, "WIDTH)", 178),
    ]))

    assert rows[0].cells["test_name"] == "MCHC(MEAN CELL HB CONCENTRATION)"
    assert rows[1].cells["test_name"] == "RDW(RED CELL DISTRIBUTION WIDTH)"
    assert rows[1].cells["result_value"] == "12.8"


def test_wbc_and_differential_count_remain_separate_and_comments_excluded():
    rows = build_table_rows(detection([
        anchor_line(1, "WBCCOUNT", 100),
        field_line(2, 116, result="18700", reference="4000-10000", unit="cell/cumm"),
        anchor_line(3, "DIFFERENTIALCOUNT", 140),
        anchor_line(4, "Comments", 180),
        anchor_line(5, "Absolute Eosinophil Count", 220),
        field_line(6, 236, result="0.3", reference="0.0-0.5", unit="x1000/cumm"),
    ]))
    processed, metadata = postprocess_rows(rows)

    names = [row.cells["test_name"] for row in processed]
    assert "White Blood Cells / Leukocytes" in names
    assert "Absolute Eosinophil Count" in names
    assert "Comments" not in names
    assert all(item["original_cells"].get("test_name") != "Comments" for item in metadata if not item["rejected"])


def test_column_alignment_diagnostics_are_reported():
    source = detection([
        anchor_line(1, "A", 100),
        field_line(2, 116, result="1", reference="1-2", unit="mg/dL"),
        anchor_line(3, "B", 140),
        field_line(4, 156, result="2", reference="2-3", unit="mg/dL"),
    ])
    build_table_rows(source)

    summary = source["row_reconstruction"]["row_alignment_summary"]
    assert summary["column_alignment"]["result_value"]["estimated_offset_y"] == 16.0
    assert "token_assignment_diagnostics" in summary
