import re
from dataclasses import replace
from typing import Any

from core.models import OCRLine, OCRToken, RawTableRow, TableLineCandidate
from layout.anchored_rows import apply_anchored_row_reconstruction
from layout.multi_row_tokens import apply_multi_row_token_safety
from layout.text_direction import (
    classify_text_script,
    direction_from_tokens,
    logical_text,
    text_direction_metadata,
)
from medical_registry.loader import registry_name_key
from postprocessing.normalizers import normalize_lab_test_name
from postprocessing.row_roles import (
    classify_row_role,
    has_meaningful_letters,
    is_known_comment_or_narrative,
    is_known_section_heading,
    is_punctuation_or_noise,
)
from utils.text import normalize_text
from utils.geometry import merge_boxes


STRUCTURED_CELL_FIELDS = {"result_value", "reference_range", "unit", "flag"}

def assign_token_to_column(
    token: OCRToken,
    columns: dict[str, Any],
    ambiguous_gaps: list[dict[str, Any]] | None = None,
) -> str | None:
    if not columns:
        return None

    for column_key, col in columns.items():
        x_min = col.get("x_min_estimated")
        x_max = col.get("x_max_estimated")

        if x_min is None:
            continue

        if x_max is None:
            if token.cx >= x_min:
                return column_key
        else:
            if x_min <= token.cx < x_max:
                return column_key

    if ambiguous_gaps:
        for gap in ambiguous_gaps:
            gap_min = gap.get("x_min")
            gap_max = gap.get("x_max")
            if gap_min is not None and gap_max is not None and gap_min <= token.cx < gap_max:
                # Token falls in a region a missing interior column would
                # have owned. Leave it genuinely unassigned rather than
                # forcing it into whichever real column happens to be
                # nearest — that silent absorption is the exact bug this
                # gap tracking exists to prevent.
                return None

    nearest_key = None
    nearest_distance = None

    for column_key, col in columns.items():
        distance = abs(token.cx - col["x_center"])
        if nearest_distance is None or distance < nearest_distance:
            nearest_distance = distance
            nearest_key = column_key

    return nearest_key


def is_noise_or_footer_line(text: str) -> bool:
    normalized = normalize_text(text)

    bad_phrases = [
        "end of report",
        "endofreport",
        "test report",
        "patient",
        "referred dr",
        "reported dt",
        "collection dt",
        "***",
        "*****",
    ]

    for phrase in bad_phrases:
        if phrase in normalized:
            return True

    return False


def build_row_from_line(
    row_id: int,
    line: OCRLine,
    columns: dict[str, Any],
    ambiguous_gaps: list[dict[str, Any]] | None = None,
) -> RawTableRow:
    candidate = build_line_candidate(line=line, columns=columns, ambiguous_gaps=ambiguous_gaps)
    return candidate_to_row(
        row_id=row_id,
        candidate=candidate,
    )


def is_valid_table_row(row: RawTableRow) -> bool:
    if is_noise_or_footer_line(row.raw_text):
        return False

    test_name = row.cells.get("test_name")
    result_value = row.cells.get("result_value")
    reference_range = row.cells.get("reference_range")
    unit = row.cells.get("unit")
    flag = row.cells.get("flag")

    if not test_name:
        return False

    if result_value or reference_range or unit or flag:
        return True

    if (row.merge_metadata or {}).get("multi_row_evidence"):
        return True
    if (row.merge_metadata or {}).get("ambiguous_field_evidence"):
        return True

    return False


def build_line_candidate(
    line: OCRLine,
    columns: dict[str, Any],
    ambiguous_gaps: list[dict[str, Any]] | None = None,
) -> TableLineCandidate:
    cells: dict[str, list[str]] = {column_key: [] for column_key in columns.keys()}
    cell_tokens: dict[str, list[dict[str, Any]]] = {column_key: [] for column_key in columns.keys()}
    source_token_indices: list[int] = []
    line_direction = direction_from_tokens(line.tokens)
    ordered_line_tokens = order_indexed_tokens_for_line(list(enumerate(line.tokens)), line_direction)

    for token_index, token in ordered_line_tokens:
        column_key = assign_token_to_column(token, columns, ambiguous_gaps)

        if column_key is None:
            continue

        cells[column_key].append(token.text)
        source_token_indices.append(token_index)
        token_record = {
            "text": token.text,
            "bbox": token.bbox,
            "confidence": token.confidence,
            "cx": token.cx,
            "cy": token.cy,
            "line_id": line.line_id,
            "token_index": token_index,
        }
        for metadata_key in [
            "page_number",
            "source_type",
            "source_reliability",
            "source_page_width",
            "source_page_height",
            "page_classification",
        ]:
            if hasattr(token, metadata_key):
                token_record[metadata_key] = getattr(token, metadata_key)
        cell_tokens[column_key].append(token_record)

    final_cells: dict[str, str | None] = {}

    for column_key in cells:
        ordered_cell_tokens = order_cell_token_dicts(cell_tokens.get(column_key, []), column_key)
        cell_tokens[column_key] = ordered_cell_tokens
        text = " ".join(str(token.get("text") or "").strip() for token in ordered_cell_tokens if str(token.get("text") or "").strip()).strip()
        final_cells[column_key] = text if text else None

    logical_raw_text = logical_text(line.tokens, line_direction)
    direction_meta = text_direction_metadata(logical_raw_text)
    direction_meta["line_direction"] = line_direction

    row_role, role_warnings = classify_row_role(
        test_name=final_cells.get("test_name"),
        result_value=final_cells.get("result_value"),
        raw_text=logical_raw_text,
        avg_confidence=line.avg_confidence,
    )
    candidate_kind = classify_candidate_kind(final_cells, row_role)

    # A value assigned through a geometrically inferred column (no OCR-matched
    # header word backing it — see header_detector.resolve_missing_interior_columns)
    # must be flagged for review, same as any other alignment concern. This
    # reuses the existing alignment_warnings -> review_reasons passthrough in
    # postprocessing/field_validation.py rather than adding new validation logic.
    inferred_fields = [
        key for key, value in final_cells.items() if value and (columns.get(key) or {}).get("inferred")
    ]
    alignment_warnings = ["inferred_column_assignment"] if inferred_fields else []

    return TableLineCandidate(
        line_index=line.line_id,
        page_index=getattr(line, "page_index", None),
        table_index=None,
        raw_text=logical_raw_text,
        test_name_raw=final_cells.get("test_name"),
        result_value_raw=final_cells.get("result_value"),
        reference_range_raw=final_cells.get("reference_range"),
        unit_raw=final_cells.get("unit"),
        flag_raw=final_cells.get("flag"),
        bounding_box=line.bbox,
        y_top=line.bbox[1],
        y_bottom=line.bbox[3],
        y_center=line.cy,
        confidence=line.avg_confidence,
        source_token_indices=source_token_indices,
        cells=final_cells,
        cell_tokens=cell_tokens,
        row_role=row_role,
        candidate_kind=candidate_kind,
        merge_metadata={
            "role_warnings": role_warnings,
            "was_consumed_as_continuation": False,
            "continuation_status": None,
            "text_direction": direction_meta,
            "alignment_warnings": alignment_warnings,
            "inferred_column_fields": inferred_fields,
        },
    )


def order_indexed_tokens_for_line(indexed_tokens: list[tuple[int, OCRToken]], direction: str) -> list[tuple[int, OCRToken]]:
    if direction == "rtl":
        return sorted(indexed_tokens, key=lambda item: (item[1].cy, -item[1].cx, item[0]))
    return sorted(indexed_tokens, key=lambda item: (item[1].cy, item[1].cx, item[0]))


def order_cell_token_dicts(tokens: list[dict[str, Any]], column_key: str) -> list[dict[str, Any]]:
    if column_key in STRUCTURED_CELL_FIELDS:
        return sorted(tokens, key=lambda token: (float(token.get("cy", 0.0)), float(token.get("cx", 0.0)), str(token.get("text") or "")))

    text = " ".join(str(token.get("text") or "") for token in tokens)
    direction = "rtl" if classify_text_script(text) in {"arabic", "mixed"} else "ltr"
    if direction == "rtl":
        return sorted(tokens, key=lambda token: (float(token.get("cy", 0.0)), -float(token.get("cx", 0.0)), str(token.get("text") or "")))
    return sorted(tokens, key=lambda token: (float(token.get("cy", 0.0)), float(token.get("cx", 0.0)), str(token.get("text") or "")))


def classify_candidate_kind(cells: dict[str, str | None], row_role: str) -> str:
    test_name = cells.get("test_name")
    field_values = [
        cells.get("result_value"),
        cells.get("reference_range"),
        cells.get("unit"),
        cells.get("flag"),
    ]
    has_field = any(bool(str(value or "").strip()) for value in field_values)

    if row_role in {"section_heading", "comment", "narrative", "footer", "noise"}:
        return row_role
    if test_name and has_field:
        return "complete_data_row"
    if test_name:
        return "name_only_continuation_candidate"
    if has_field:
        return "field_only_continuation_candidate"
    return "unresolved_line"


def candidate_to_row(row_id: int, candidate: TableLineCandidate) -> RawTableRow:
    alignment_warnings = list(candidate.merge_metadata.get("alignment_warnings") or [])
    multi_row_evidence = list(candidate.merge_metadata.get("multi_row_evidence") or [])
    alignment = candidate.merge_metadata.get("alignment")
    ambiguous_field_evidence = list(candidate.merge_metadata.get("ambiguous_field_evidence") or [])
    ignored_noise_tokens = list(candidate.merge_metadata.get("ignored_noise_tokens") or [])
    text_direction = dict(candidate.merge_metadata.get("text_direction") or {})

    return RawTableRow(
        row_id=row_id,
        line_id=candidate.line_index,
        raw_text=candidate.raw_text,
        bbox=candidate.bounding_box,
        avg_confidence=candidate.confidence,
        cells=dict(candidate.cells),
        cell_tokens={key: list(value) for key, value in candidate.cell_tokens.items()},
        merge_metadata={
            "was_merged": False,
            "merged_line_count": 1,
            "merged_line_indices": [candidate.line_index],
            "original_line_texts": [candidate.raw_text],
            "merge_reason": None,
            "merge_confidence": None,
            "deterministic_rule_id": None,
            "candidate_kind": candidate.candidate_kind,
            "page_index": candidate.page_index,
            "table_index": candidate.table_index,
            "alignment_warnings": alignment_warnings,
            "multi_row_evidence": multi_row_evidence,
            "alignment": alignment,
            "ambiguous_field_evidence": ambiguous_field_evidence,
            "ignored_noise_tokens": ignored_noise_tokens,
            "text_direction": text_direction,
        },
    )


def has_structured_fields(candidate: TableLineCandidate) -> bool:
    return any(
        bool(str(value or "").strip())
        for value in [
            candidate.result_value_raw,
            candidate.reference_range_raw,
            candidate.unit_raw,
            candidate.flag_raw,
        ]
    )


def _looks_numeric(value: str | None) -> bool:
    return bool(value) and bool(re.search(r"\d", str(value)))


def has_strong_structured_evidence(candidate: TableLineCandidate) -> bool:
    """A stricter bar than has_structured_fields(): a numeric-looking result
    value, or at least two of the four structured fields populated together.
    Used only to locate the table's real end boundary, so one stray footer
    word that happens to land inside a single column's x-range can never by
    itself push the boundary down and make the footer look like it belongs.
    """
    if _looks_numeric(candidate.result_value_raw):
        return True
    populated = sum(
        bool(str(value or "").strip())
        for value in [
            candidate.result_value_raw,
            candidate.reference_range_raw,
            candidate.unit_raw,
            candidate.flag_raw,
        ]
    )
    return populated >= 2


def find_table_end_boundary(candidates: list[TableLineCandidate]) -> float | None:
    """Geometry + structured-row evidence only -- never phrase matching.

    Returns an effective Y boundary just below the last candidate with
    strong structured evidence of being genuine table data -- its y_bottom
    plus the same vertical-gap allowance is_vertically_close() already uses
    for a wrapped test-name continuation (so a real multi-line test name
    that legitimately wraps onto the next physical line is never treated as
    "outside the table"). Used to stop a trailing footer/disclaimer/
    signature line -- one that sits further below than any real continuation
    ever would -- from being merged onto the last real row; see
    classify_continuation_candidate(). Identical for image and PDF input:
    both funnel through this same build_table_rows()/
    merge_continuation_candidates() path regardless of source format.
    """
    structured = [candidate for candidate in candidates if has_strong_structured_evidence(candidate)]
    if not structured:
        return None
    last = max(structured, key=lambda candidate: float(candidate.y_bottom))
    height = max(1.0, float(last.y_bottom) - float(last.y_top))
    margin = max(24.0, height * 1.5)
    return float(last.y_bottom) + margin


def normalize_merged_name(parts: list[str | None]) -> str:
    text = " ".join(str(part or "").strip() for part in parts if str(part or "").strip())
    text = re.sub(r"\s+", " ", text).strip()
    text = text.replace("( ", "(").replace(" )", ")")
    return text


def is_section_heading_fragment(text: str | None) -> bool:
    key = registry_name_key(text)
    if is_known_section_heading(text):
        return True
    return key in {
        "differential leucocyte",
        "differential leukocyte",
        "count %",
        "count absolute",
        "count",
    }


def is_known_complete_test_name(text: str | None) -> bool:
    if not text:
        return False
    normalized, meta = normalize_lab_test_name(text)
    if normalized != text and meta.get("normalization_status") in {"exact", "alias_exact", "context_exact"}:
        return True
    return meta.get("normalization_status") in {"exact", "alias_exact", "context_exact"}


def vertical_gap(previous: RawTableRow, candidate: TableLineCandidate) -> float:
    return float(candidate.y_top) - float(previous.bbox[3])


def is_vertically_close(previous: RawTableRow, candidate: TableLineCandidate) -> bool:
    previous_height = max(1.0, float(previous.bbox[3] - previous.bbox[1]))
    gap = vertical_gap(previous, candidate)
    return -max(12.0, previous_height * 0.5) <= gap <= max(24.0, previous_height * 1.5)


def is_same_page_and_table(previous: RawTableRow, candidate: TableLineCandidate) -> bool:
    previous_meta = previous.merge_metadata or {}
    previous_page = previous_meta.get("page_index")
    previous_table = previous_meta.get("table_index")

    if previous_page is not None and candidate.page_index is not None and previous_page != candidate.page_index:
        return False
    if previous_table is not None and candidate.table_index is not None and previous_table != candidate.table_index:
        return False
    return True


def classify_continuation_candidate(
    previous_row: RawTableRow | None,
    candidate: TableLineCandidate,
    table_end_boundary: float | None = None,
) -> tuple[bool, str]:
    if previous_row is None:
        return False, "no_previous_data_row"
    if is_section_heading_fragment(candidate.test_name_raw) or is_section_heading_fragment(candidate.raw_text):
        return False, "blocked_structural_heading_compact_match"
    if candidate.candidate_kind != "name_only_continuation_candidate":
        return False, f"candidate_kind_{candidate.candidate_kind}"
    if not previous_row.cells.get("test_name") or not has_structured_row_fields(previous_row):
        return False, "previous_row_not_complete_data"
    if has_structured_fields(candidate):
        return False, "candidate_has_structured_fields"
    if not is_same_page_and_table(previous_row, candidate):
        return False, "page_or_table_boundary"
    if not is_vertically_close(previous_row, candidate):
        return False, "vertical_gap_too_large"
    if not candidate.test_name_raw or not has_meaningful_letters(candidate.test_name_raw):
        return False, "no_meaningful_text"
    if is_punctuation_or_noise(candidate.test_name_raw):
        return False, "punctuation_or_noise"
    if is_known_comment_or_narrative(candidate.test_name_raw) or is_known_comment_or_narrative(candidate.raw_text):
        return False, "comment_or_narrative"
    if is_known_complete_test_name(candidate.test_name_raw):
        return False, "candidate_is_known_complete_test"
    # Geometry-only guard, placed last so any already-understood reason
    # (known heading, comment, wrong page/table, vertical gap, etc.) is
    # still reported as itself rather than being masked by this generic
    # check. Catches trailing footer/disclaimer text that is not in any
    # known phrase list and would otherwise be close enough vertically to
    # get glued onto the last real row's test name as a "continuation".
    if table_end_boundary is not None and float(candidate.y_top) > table_end_boundary:
        return False, "outside_table_region"
    return True, "test_name_continuation_below"


def has_structured_row_fields(row: RawTableRow) -> bool:
    return any(
        bool(str(row.cells.get(key) or "").strip())
        for key in ["result_value", "reference_range", "unit", "flag"]
    )


def combined_confidence(previous: RawTableRow, candidate: TableLineCandidate) -> float | None:
    values = [
        token.get("confidence")
        for tokens in previous.cell_tokens.values()
        for token in tokens
        if token.get("confidence") is not None
    ]
    values.extend(
        token.get("confidence")
        for tokens in candidate.cell_tokens.values()
        for token in tokens
        if token.get("confidence") is not None
    )
    if not values:
        return None
    return sum(float(value) for value in values) / len(values)


def merge_test_name_continuation(previous: RawTableRow, candidate: TableLineCandidate, reason: str) -> RawTableRow:
    previous_meta = previous.merge_metadata or {}
    previous_texts = list(previous_meta.get("original_line_texts") or [previous.raw_text])
    previous_indices = list(previous_meta.get("merged_line_indices") or [previous.line_id])
    merged_name = normalize_merged_name([previous.cells.get("test_name"), candidate.test_name_raw])
    merged_raw_text = normalize_merged_name([previous.raw_text, candidate.raw_text])

    cells = dict(previous.cells)
    cells["test_name"] = merged_name

    cell_tokens = {key: list(value) for key, value in previous.cell_tokens.items()}
    cell_tokens.setdefault("test_name", [])
    cell_tokens["test_name"].extend(candidate.cell_tokens.get("test_name", []))

    merged_metadata = {
        "was_merged": True,
        "merged_line_count": len(previous_indices) + 1,
        "merged_line_indices": previous_indices + [candidate.line_index],
        "original_line_texts": previous_texts + [candidate.raw_text],
        "merge_reason": reason,
        "merge_confidence": 1.0,
        "deterministic_rule_id": "test_name_continuation_below_v1",
        "candidate_kind": previous_meta.get("candidate_kind", "complete_data_row"),
        "page_index": previous_meta.get("page_index", candidate.page_index),
        "table_index": previous_meta.get("table_index", candidate.table_index),
        "combined_confidence_method": "mean_of_available_source_token_confidences",
        "alignment_warnings": list(dict.fromkeys(
            list(previous_meta.get("alignment_warnings") or [])
            + list(candidate.merge_metadata.get("alignment_warnings") or [])
        )),
        "multi_row_evidence": list(previous_meta.get("multi_row_evidence") or [])
        + list(candidate.merge_metadata.get("multi_row_evidence") or []),
        "alignment": previous_meta.get("alignment"),
        "text_direction": previous_meta.get("text_direction"),
    }

    return replace(
        previous,
        raw_text=merged_raw_text,
        bbox=merge_boxes([previous.bbox, candidate.bounding_box]),
        avg_confidence=combined_confidence(previous, candidate),
        cells=cells,
        cell_tokens=cell_tokens,
        merge_metadata=merged_metadata,
    )


def merge_continuation_candidates(candidates: list[TableLineCandidate]) -> tuple[list[RawTableRow], dict[str, Any]]:
    rows: list[RawTableRow] = []
    rejected_continuations = []
    ambiguous_continuations = []
    consumed_line_indices = set()
    multi_row_summary = apply_multi_row_token_safety(candidates)
    row_alignment_summary = apply_anchored_row_reconstruction(candidates)
    table_end_boundary = find_table_end_boundary(candidates)

    for candidate in candidates:
        candidate.candidate_kind = classify_candidate_kind(candidate.cells, candidate.row_role)

    for candidate in candidates:
        previous_row = rows[-1] if rows else None
        should_merge, reason = classify_continuation_candidate(previous_row, candidate, table_end_boundary)

        if should_merge and previous_row is not None:
            rows[-1] = merge_test_name_continuation(previous_row, candidate, reason)
            consumed_line_indices.add(candidate.line_index)
            continue

        # A wide trailing sentence (a footer/disclaimer spanning the full
        # page width) can accidentally spill one stray word into a column's
        # x-range and look like a "complete_data_row" rather than a
        # name-only continuation -- classify_continuation_candidate() above
        # never even sees it, since that path is reserved for candidates
        # with a populated test_name and no other fields. Catch that case
        # here, geometrically, before it can become a row of its own: only
        # candidates that themselves carry strong structured evidence (a
        # real trailing data row) survive past the established table end.
        if (
            table_end_boundary is not None
            and float(candidate.y_top) > table_end_boundary
            and not has_strong_structured_evidence(candidate)
        ):
            rejected_continuations.append(
                {
                    "line_index": candidate.line_index,
                    "raw_text": candidate.raw_text,
                    "reason": "outside_table_region",
                }
            )
            continue

        if (
            candidate.candidate_kind == "name_only_continuation_candidate"
            or reason == "blocked_structural_heading_compact_match"
            or reason == "outside_table_region"
        ):
            rejected_continuations.append(
                {
                    "line_index": candidate.line_index,
                    "raw_text": candidate.raw_text,
                    "reason": reason,
                }
            )
        elif candidate.candidate_kind == "field_only_continuation_candidate":
            ambiguous_continuations.append(
                {
                    "line_index": candidate.line_index,
                    "raw_text": candidate.raw_text,
                    "reason": "field_only_continuation_not_supported",
                }
            )

        candidate_row = candidate_to_row(row_id=len(rows), candidate=candidate)
        if is_valid_table_row(candidate_row):
            rows.append(candidate_row)

    for row_id, row in enumerate(rows):
        row.row_id = row_id

    summary = {
        "physical_line_count": len(candidates),
        "final_logical_row_count": len(rows),
        "merged_row_count": sum(1 for row in rows if (row.merge_metadata or {}).get("was_merged")),
        "consumed_continuation_line_count": len(consumed_line_indices),
        "consumed_continuation_line_indices": sorted(consumed_line_indices),
        "rejected_continuation_candidates": rejected_continuations,
        "ambiguous_continuation_candidates": ambiguous_continuations,
        "table_end_boundary": table_end_boundary,
        "merge_details": [
            row.merge_metadata
            for row in rows
            if (row.merge_metadata or {}).get("was_merged")
        ],
        "multi_row_token_safety": multi_row_summary,
        "row_alignment_summary": row_alignment_summary,
    }
    return rows, summary


def build_table_rows(detection_result: dict[str, Any]) -> list[RawTableRow]:
    if not detection_result["found"]:
        return []

    columns = detection_result["columns"]
    lines: list[OCRLine] = detection_result["lines"]
    ambiguous_gaps = detection_result.get("ambiguous_gaps") or []

    header_line_id = detection_result["header_line"]["line_id"]
    header_cy = detection_result["header_line"]["cy"]

    candidates: list[TableLineCandidate] = []

    for line in lines:
        if line.line_id == header_line_id:
            continue

        if line.cy <= header_cy:
            continue

        candidates.append(build_line_candidate(line=line, columns=columns, ambiguous_gaps=ambiguous_gaps))

    rows, reconstruction_summary = merge_continuation_candidates(candidates)
    detection_result["row_reconstruction"] = reconstruction_summary
    return rows
