import pytest

from core.models import OCRLine, OCRToken
from layout.row_builder import build_line_candidate, build_table_rows, merge_continuation_candidates
from postprocessing.row_postprocessor import postprocess_rows
from postprocessing.row_roles import classify_row_role


def token(text, x1, y1, x2, y2, confidence=0.99):
    return OCRToken(
        text=text,
        bbox=[x1, y1, x2, y2],
        confidence=confidence,
        cx=(x1 + x2) / 2,
        cy=(y1 + y2) / 2,
    )


def line(line_id, tokens):
    bbox = [
        min(item.bbox[0] for item in tokens),
        min(item.bbox[1] for item in tokens),
        max(item.bbox[2] for item in tokens),
        max(item.bbox[3] for item in tokens),
    ]
    return OCRLine(
        line_id=line_id,
        text=" ".join(item.text for item in tokens).strip(),
        tokens=tokens,
        bbox=bbox,
        avg_confidence=sum(item.confidence for item in tokens if item.confidence is not None) / len(tokens),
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
    header = line(0, [token("Test", 40, 10, 80, 20), token("Result", 240, 10, 300, 20)])
    return {
        "found": True,
        "columns": columns(),
        "header_line": {"line_id": 0, "cy": header.cy, "text": header.text, "bbox": header.bbox},
        "lines": [header] + lines,
    }


def data_line(line_id, name, result="35.22", reference="30 to 36", unit_text="g/dl", y=100, flag=None):
    parts = [
        token(name, 40, y, 180, y + 12),
        token(result, 245, y, 310, y + 12),
        token(reference, 390, y, 520, y + 12),
        token(unit_text, 590, y, 650, y + 12),
    ]
    if flag:
        parts.append(token(flag, 730, y, 760, y + 12))
    return line(line_id, parts)


def continuation_line(line_id, text, y=118, x1=45, x2=180, confidence=0.96):
    return line(line_id, [token(text, x1, y, x2, y + 12, confidence=confidence)])


def test_merges_mchc_name_continuation_and_preserves_fields():
    rows = build_table_rows(
        detection(
            [
                data_line(1, "MCHC(MEAN CELL HB", result="35.22", reference="30 to 36", unit_text="g/dl"),
                continuation_line(2, "CONCENTRATION)"),
            ]
        )
    )

    assert len(rows) == 1
    row = rows[0]
    assert row.cells["test_name"] == "MCHC(MEAN CELL HB CONCENTRATION)"
    assert row.cells["result_value"] == "35.22"
    assert row.cells["reference_range"] == "30 to 36"
    assert row.cells["unit"] == "g/dl"
    assert row.bbox == [40, 100, 650, 130]
    assert {item["line_id"] for item in row.cell_tokens["test_name"]} == {1, 2}
    assert row.merge_metadata["was_merged"] is True
    assert row.merge_metadata["merged_line_indices"] == [1, 2]

    processed, metadata = postprocess_rows(rows)
    assert processed[0].cells["test_name"] == "Mean Corpuscular Hemoglobin Concentration"
    assert metadata[0]["corrections"]["test_name"]["raw_value"] == "MCHC(MEAN CELL HB CONCENTRATION)"


def test_merges_rdw_name_continuation_after_registry_resolution():
    rows = build_table_rows(
        detection(
            [
                data_line(1, "RDW(RED CELL DISTRIBUTION", result="14.5", reference="11 to 16", unit_text="%"),
                continuation_line(2, "WIDTH)"),
            ]
        )
    )

    processed, _ = postprocess_rows(rows)

    assert rows[0].cells["test_name"] == "RDW(RED CELL DISTRIBUTION WIDTH)"
    assert processed[0].cells["test_name"] == "Red Cell Distribution Width (Coefficient of Variation)"


def test_merges_three_line_long_test_name():
    rows = build_table_rows(
        detection(
            [
                data_line(1, "UNLISTED LONG", result="1.0", reference="0 to 2", unit_text="mg/dl"),
                continuation_line(2, "TEST NAME"),
                continuation_line(3, "WITH PARENTHESES)", y=136),
            ]
        )
    )

    assert rows[0].cells["test_name"] == "UNLISTED LONG TEST NAME WITH PARENTHESES)"
    assert rows[0].merge_metadata["merged_line_count"] == 3
    assert rows[0].merge_metadata["original_line_texts"] == [
        "UNLISTED LONG 1.0 0 to 2 mg/dl",
        "TEST NAME",
        "WITH PARENTHESES)",
    ]


def test_continuation_whitespace_is_normalized():
    rows = build_table_rows(
        detection(
            [
                data_line(1, "RDW(RED CELL DISTRIBUTION", result="14.5", reference="11 to 16", unit_text="%"),
                continuation_line(2, "  WIDTH)  "),
            ]
        )
    )

    assert rows[0].cells["test_name"] == "RDW(RED CELL DISTRIBUTION WIDTH)"


def test_flag_is_preserved_during_merge():
    rows = build_table_rows(
        detection(
            [
                data_line(1, "UNLISTED LONG", result="12", reference="0 to 10", unit_text="mg/dl", flag="H"),
                continuation_line(2, "TEST NAME"),
            ]
        )
    )

    assert rows[0].cells["flag"] == "H"


def test_two_complete_adjacent_rows_are_not_merged():
    rows = build_table_rows(
        detection(
            [
                data_line(1, "ALBUMIN", result="3.8", reference="3.5 to 5.0", unit_text="g/dl"),
                data_line(2, "A/G RATIO", result="1.2", reference="1 to 2", unit_text="", y=118),
            ]
        )
    )

    assert len(rows) == 2
    assert all(not row.merge_metadata["was_merged"] for row in rows)


@pytest.mark.parametrize(
    "bad_text",
    [
        "MORPHOLOGICAL EVALUATION",
        "Comments",
        "SAMPLE HAS BEEN PROCESSED ON FULLY AUTOMATED BLOOD CELL ANALYSER",
        "End Of Report",
        "-:.",
    ],
)
def test_non_result_lines_are_not_merged_into_medical_row(bad_text):
    rows = build_table_rows(
        detection(
            [
                data_line(1, "ALBUMIN", result="3.8", reference="3.5 to 5.0", unit_text="g/dl"),
                continuation_line(2, bad_text),
            ]
        )
    )

    assert len(rows) == 1
    assert rows[0].cells["test_name"] == "ALBUMIN"
    assert rows[0].merge_metadata["was_merged"] is False


def test_large_y_gap_blocks_merge():
    rows = build_table_rows(
        detection(
            [
                data_line(1, "RDW(RED CELL DISTRIBUTION", result="14.5", reference="11 to 16", unit_text="%"),
                continuation_line(2, "WIDTH)", y=180),
            ]
        )
    )

    assert rows[0].cells["test_name"] == "RDW(RED CELL DISTRIBUTION"
    assert rows[0].merge_metadata["was_merged"] is False


def test_different_column_alignment_blocks_merge():
    rows = build_table_rows(
        detection(
            [
                data_line(1, "RDW(RED CELL DISTRIBUTION", result="14.5", reference="11 to 16", unit_text="%"),
                continuation_line(2, "WIDTH)", x1=250, x2=330),
            ]
        )
    )

    assert rows[0].cells["test_name"] == "RDW(RED CELL DISTRIBUTION"
    assert rows[0].merge_metadata["was_merged"] is False


def test_page_boundary_blocks_merge():
    first = build_line_candidate(data_line(1, "RDW(RED CELL DISTRIBUTION", result="14.5", reference="11 to 16", unit_text="%"), columns())
    second = build_line_candidate(continuation_line(2, "WIDTH)"), columns())
    first.page_index = 0
    second.page_index = 1

    rows, _ = merge_continuation_candidates([first, second])

    assert rows[0].merge_metadata["was_merged"] is False


def test_table_boundary_blocks_merge():
    first = build_line_candidate(data_line(1, "RDW(RED CELL DISTRIBUTION", result="14.5", reference="11 to 16", unit_text="%"), columns())
    second = build_line_candidate(continuation_line(2, "WIDTH)"), columns())
    first.table_index = 0
    second.table_index = 1

    rows, _ = merge_continuation_candidates([first, second])

    assert rows[0].merge_metadata["was_merged"] is False


@pytest.mark.parametrize(
    "second_line",
    [
        data_line(2, "Platelets", result="250", reference="", unit_text="", y=118),
        data_line(2, "Platelets", result="250", reference="", unit_text="x1000/cumm", y=118),
    ],
)
def test_legitimate_rows_with_missing_range_or_unit_are_not_continuations(second_line):
    rows = build_table_rows(
        detection(
            [
                data_line(1, "ALBUMIN", result="3.8", reference="3.5 to 5.0", unit_text="g/dl"),
                second_line,
            ]
        )
    )

    assert len(rows) == 2
    assert rows[1].cells["test_name"] == "Platelets"


@pytest.mark.parametrize(
    ("first_text", "second_text"),
    [
        ("DIFFERENTIAL LEUCOCYTE", "COUNT (%)"),
        ("DIFFERENTIAL LEUCOCYTE", "COUNT (ABSOLUTE)"),
    ],
)
def test_split_section_heading_remains_rejected(first_text, second_text):
    rows = build_table_rows(detection([continuation_line(1, first_text, y=100), continuation_line(2, second_text, y=118)]))

    assert rows == []


@pytest.mark.parametrize(
    "heading",
    [
        "DIFFERENTIALCOUNT",
        "DIFFERENTIAL COUNT",
        "DIFFERENTIAL  COUNT",
        "DIFFERENTIAL-COUNT",
        "DIFFERENTIALLEUCOCYTECOUNT",
        "DIFFERENTIALLEUCOCYTECOUNT(%)",
        "DIFFERENTIALLEUCOCYTECOUNT(ABSOLUTE)",
        "MORPHOLOGICALEVALUATION",
        "BLOODCOUNTWITHOUTINDICES",
        "COMPLETEBLOODCOUNT",
    ],
)
def test_compact_structural_headings_are_rejected(heading):
    role, warnings = classify_row_role(test_name=heading, raw_text=heading)

    assert role == "section_heading"
    assert warnings == ["known section heading"]


@pytest.mark.parametrize("heading", ["DIFFERENTIALCOUNT", "DIFFERENTIAL COUNT", "DIFFERENTIAL-COUNT"])
def test_wbccount_followed_by_differential_count_variant_does_not_merge(heading):
    source = detection(
        [
            data_line(1, "WBCCOUNT", result="18700", reference="4000-10000", unit_text="cell/cumm"),
            continuation_line(2, heading),
        ]
    )
    rows = build_table_rows(source)
    processed, metadata = postprocess_rows(rows)

    assert len(processed) == 1
    assert processed[0].cells["test_name"] == "White Blood Cells / Leukocytes"
    assert rows[0].cells["test_name"] == "WBCCOUNT"
    assert rows[0].merge_metadata["was_merged"] is False
    assert "WBCCOUNT DIFFERENTIALCOUNT" not in [row.raw_text for row in rows]
    assert any(
        item["raw_text"] == heading and item["reason"] == "blocked_structural_heading_compact_match"
        for item in source["row_reconstruction"]["rejected_continuation_candidates"]
    )
    assert all(item["original_cells"].get("test_name") != heading for item in metadata if not item.get("rejected"))


def test_cbc03_wbccount_differentialcount_runtime_sequence_fixture():
    rows = build_table_rows(
        detection(
            [
                data_line(1, "WBCCOUNT", result="18700", reference="4000-10000", unit_text="cell/cumm"),
                continuation_line(2, "DIFFERENTIALCOUNT"),
                data_line(3, "NEUTROPHILS", result="61", reference="35-70", unit_text="%", y=136),
            ]
        )
    )
    processed, _ = postprocess_rows(rows)
    names = [row.cells["test_name"] for row in processed]

    assert names == ["White Blood Cells / Leukocytes", "Neutrophils Percentage"]
    assert all("WBCCOUNT DIFFERENTIALCOUNT" not in row.raw_text for row in rows)


def test_unknown_structured_medical_row_is_preserved_as_unresolved():
    rows = build_table_rows(
        detection(
            [
                data_line(1, "UNKNOWN BIOMARKER", result="12.5", reference="5-20", unit_text="mg/L"),
            ]
        )
    )
    processed, metadata = postprocess_rows(rows)

    assert len(processed) == 1
    assert processed[0].cells["test_name"] == "UNKNOWN BIOMARKER"
    assert processed[0].cells["result_value"] == "12.5"
    assert processed[0].cells["unit"] == "mg/L"
    assert processed[0].cells["reference_range"] == "5-20"
    test_meta = metadata[0]["corrections"]["test_name"]
    assert test_meta["raw_value"] == "UNKNOWN BIOMARKER"
    assert test_meta["canonical_name"] is None
    assert test_meta["test_code"] is None
    assert test_meta["normalization_status"] == "unresolved"


def test_punctuation_noise_and_comments_remain_rejected_after_compact_heading_fix():
    rows = build_table_rows(
        detection(
            [
                continuation_line(1, "-:.", y=100),
                continuation_line(2, "Comments", y=118),
            ]
        )
    )

    assert rows == []


# ---------------------------------------------------------------------------
# Geometry + structured-row evidence table-end boundary (shared for
# image/PDF input, never a hardcoded phrase list).
# ---------------------------------------------------------------------------

def test_novel_footer_text_beyond_boundary_is_not_merged_into_last_row():
    # "Synthetic data disclaimer text" is not in any known comment/narrative/
    # section-heading phrase list, so the *old* purely phrase-based
    # continuation guard would have let it glue onto ALBUMIN's test name.
    # It sits well beyond the table's real end boundary (last structured row
    # y_bottom=112, margin=24 -> boundary=136), unlike a genuine wrapped
    # test-name continuation which sits immediately below.
    rows = build_table_rows(
        detection(
            [
                data_line(1, "ALBUMIN", result="3.8", reference="3.5 to 5.0", unit_text="g/dl"),
                continuation_line(2, "Synthetic data disclaimer text", y=170),
            ]
        )
    )

    assert len(rows) == 1
    assert rows[0].cells["test_name"] == "ALBUMIN"
    assert rows[0].merge_metadata["was_merged"] is False


def test_novel_footer_text_beyond_boundary_does_not_become_its_own_row():
    rows = build_table_rows(
        detection(
            [
                data_line(1, "ALBUMIN", result="3.8", reference="3.5 to 5.0", unit_text="g/dl"),
                continuation_line(2, "Synthetic data disclaimer text", y=170),
            ]
        )
    )

    assert [row.cells["test_name"] for row in rows] == ["ALBUMIN"]


def test_footer_exclusion_reason_is_geometric_not_a_phrase_match():
    # The broad geometric table-end guard runs before the continuation-merge
    # classification, so any candidate beyond the boundary is reported as
    # "outside_table_region" -- one consistent geometric reason, regardless
    # of whether it would also have failed the narrower local vertical-gap
    # check inside classify_continuation_candidate().
    source = detection(
        [
            data_line(1, "ALBUMIN", result="3.8", reference="3.5 to 5.0", unit_text="g/dl"),
            continuation_line(2, "Synthetic data disclaimer text", y=170),
        ]
    )
    build_table_rows(source)

    reasons = [
        item["reason"]
        for item in source["row_reconstruction"]["rejected_continuation_candidates"]
        if item["raw_text"] == "Synthetic data disclaimer text"
    ]
    assert reasons == ["outside_table_region"]
    assert source["row_reconstruction"]["table_end_boundary"] == pytest.approx(136.0)


def test_table_end_boundary_rejects_footer_too_close_to_a_weak_trailing_row():
    # CALCIUM only has a reference range (one structured field): it does not
    # extend the table-end boundary set by ALBUMIN's full structured evidence,
    # but it is itself still within that boundary, so it is accepted as its
    # own row and becomes the *immediately preceding* row for the footer that
    # follows. The footer sits close enough below CALCIUM to satisfy the
    # local vertical-gap check (13px, well inside its 24px allowance) -- only
    # the table-wide structured-evidence boundary (anchored to ALBUMIN, the
    # last row with strong evidence) still catches it. This proves the new
    # boundary adds real coverage beyond the pre-existing local gap check,
    # not just a redundant duplicate of it.
    source = detection(
        [
            data_line(1, "ALBUMIN", result="3.8", reference="3.5 to 5.0", unit_text="g/dl", y=100),
            line(2, [token("CALCIUM", 40, 120, 180, 132), token("8.5 to 10.5", 390, 120, 520, 132)]),
            continuation_line(3, "Synthetic data disclaimer text", y=145),
        ]
    )
    rows = build_table_rows(source)

    assert [row.cells["test_name"] for row in rows] == ["ALBUMIN", "CALCIUM"]

    reasons = [
        item["reason"]
        for item in source["row_reconstruction"]["rejected_continuation_candidates"]
        if item["raw_text"] == "Synthetic data disclaimer text"
    ]
    assert reasons == ["outside_table_region"]
    assert source["row_reconstruction"]["table_end_boundary"] == pytest.approx(136.0)


def test_wrapped_continuation_immediately_below_boundary_still_merges():
    # A genuine multi-line test name wraps onto the very next physical line
    # and must not be caught by the same geometric guard that blocks a
    # distant footer.
    rows = build_table_rows(
        detection(
            [
                data_line(1, "VERY LONG TEST", result="3.8", reference="3.5 to 5.0", unit_text="g/dl"),
                continuation_line(2, "NAME CONTINUED", y=118),
            ]
        )
    )

    assert len(rows) == 1
    assert rows[0].cells["test_name"] == "VERY LONG TEST NAME CONTINUED"
    assert rows[0].merge_metadata["was_merged"] is True


def test_no_boundary_established_when_no_structured_row_exists():
    # With no structured evidence anywhere, the geometric guard must not
    # fire at all -- it has nothing reliable to compare against.
    source = detection([continuation_line(1, "Some unresolved text", y=100)])
    build_table_rows(source)

    assert source["row_reconstruction"]["table_end_boundary"] is None
