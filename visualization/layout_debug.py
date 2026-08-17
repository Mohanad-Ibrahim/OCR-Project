from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import cv2

from core.models import RawTableRow
from exporters.json_exporter import line_to_dict, rows_to_json, token_to_dict
from io_utils.image_io import save_image
from visualization.drawer import (
    COLUMN_COLORS,
    draw_columns_and_rows,
    draw_detected_columns,
    draw_table_rows,
    draw_text_with_background,
)


EXPECTED_COLUMNS = ["test_name", "result_value", "unit", "reference_range", "flag"]

CONFIDENCE_HIGH = 0.85
CONFIDENCE_MEDIUM = 0.6

LINE_PALETTE = [
    (230, 120, 20), (30, 190, 230), (60, 200, 60), (200, 60, 200),
    (0, 140, 255), (200, 200, 0), (120, 60, 220), (0, 200, 160),
    (220, 100, 100), (100, 220, 220), (160, 160, 60), (60, 60, 200),
]

STATUS_COLORS = {
    "accepted": (0, 190, 0),
    "accepted_with_warnings": (0, 190, 0),
    "needs_review": (0, 140, 255),
    "rejected": (0, 0, 220),
}

# Distinct, fixed colors for the new column states introduced by conservative
# missing-column handling — kept visually different from the semantic
# COLUMN_COLORS palette so they never get confused with a real detected column.
INFERRED_COLUMN_COLOR = (0, 215, 255)  # gold
AMBIGUOUS_GAP_COLOR = (128, 128, 128)  # neutral gray


def _bbox_i(bbox: list[float]) -> tuple[int, int, int, int]:
    x1, y1, x2, y2 = [int(round(v)) for v in bbox]
    return x1, y1, x2, y2


def _confidence_color(confidence: float | None) -> tuple[int, int, int]:
    if confidence is None:
        return (0, 140, 255)
    if confidence >= CONFIDENCE_HIGH:
        return (0, 190, 0)
    if confidence >= CONFIDENCE_MEDIUM:
        return (0, 140, 255)
    return (0, 0, 220)


def _confidence_band(confidence: float | None) -> str:
    if confidence is None:
        return "unknown"
    if confidence >= CONFIDENCE_HIGH:
        return "high"
    if confidence >= CONFIDENCE_MEDIUM:
        return "medium"
    return "low"


def _is_suspicious_short_token(text: str | None) -> bool:
    return len(str(text or "").strip()) <= 2


def _compact_label(image, text: str, x: float, y: float, color, scale: float = 0.38) -> None:
    font = cv2.FONT_HERSHEY_SIMPLEX
    thickness = 1
    x = max(2, int(x))
    y = max(12, int(y))
    (tw, th), baseline = cv2.getTextSize(text, font, scale, thickness)
    cv2.rectangle(image, (x - 1, y - th - 3), (x + tw + 1, y + baseline + 1), (255, 255, 255), -1)
    cv2.putText(image, text, (x, y), font, scale, color, thickness, cv2.LINE_AA)


def _draw_dashed_line(image, pt1, pt2, color, thickness: int = 2, dash_len: int = 10) -> None:
    x1, y1 = pt1
    x2, y2 = pt2
    length = max(1.0, ((x2 - x1) ** 2 + (y2 - y1) ** 2) ** 0.5)
    steps = int(length // dash_len)
    for i in range(0, steps, 2):
        start_ratio = i / steps
        end_ratio = min(1.0, (i + 1) / steps)
        sx = int(x1 + (x2 - x1) * start_ratio)
        sy = int(y1 + (y2 - y1) * start_ratio)
        ex = int(x1 + (x2 - x1) * end_ratio)
        ey = int(y1 + (y2 - y1) * end_ratio)
        cv2.line(image, (sx, sy), (ex, ey), color, thickness)


def _translucent_rect(image, pt1, pt2, color, alpha: float = 0.16) -> None:
    overlay = image.copy()
    cv2.rectangle(overlay, pt1, pt2, color, -1)
    cv2.addWeighted(overlay, alpha, image, 1 - alpha, 0, image)


def _line_lookup(detection_result: dict[str, Any]) -> dict[int, Any]:
    return {line.line_id: line for line in (detection_result.get("lines") or [])}


def draw_token_overlay(image, tokens: list[Any]):
    annotated = image.copy()
    for token in tokens:
        x1, y1, x2, y2 = _bbox_i(token.bbox)
        color = _confidence_color(token.confidence)
        cv2.rectangle(annotated, (x1, y1), (x2, y2), color, 1)
        conf_text = "n/a" if token.confidence is None else f"{token.confidence:.2f}"
        height = y2 - y1
        label = f"{token.text} c={conf_text} cx={int(token.cx)} cy={int(token.cy)} h={height}"
        _compact_label(annotated, label, x1, y1 - 3, color)
    draw_text_with_background(
        annotated,
        f"tokens={len(tokens)} green=high(>=0.85) orange=medium(>=0.60) red=low",
        10, 24, (40, 40, 40),
    )
    return annotated


def draw_lines_overlay(image, detection_result: dict[str, Any], y_tolerance: int):
    annotated = image.copy()
    lines = detection_result.get("lines") or []
    for index, line in enumerate(lines):
        color = LINE_PALETTE[index % len(LINE_PALETTE)]
        x1, y1, x2, y2 = _bbox_i(line.bbox)
        cv2.rectangle(annotated, (x1, y1), (x2, y2), color, 2)
        for token in line.tokens:
            cv2.circle(annotated, (int(token.cx), int(token.cy)), 3, color, -1)
        height = y2 - y1
        text_preview = (line.text or "")[:60]
        label = f"L{line.line_id} cy={int(line.cy)} h={height} tok={len(line.tokens)} y_tol={y_tolerance} :: {text_preview}"
        _compact_label(annotated, label, x1, y1 - 3, color, scale=0.42)
    draw_text_with_background(annotated, f"reconstructed lines={len(lines)}", 10, 24, (40, 40, 40))
    return annotated


def _matched_token_spans(matches: list[dict[str, Any]]) -> set[str]:
    spans: set[str] = set()
    for match in matches:
        spans.add(str(match.get("matched_text") or "").strip())
    return spans


def draw_header_candidates_overlay(image, detection_result: dict[str, Any]):
    annotated = image.copy()
    candidates = detection_result.get("candidate_lines") or []
    winner_line_id = (detection_result.get("header_line") or {}).get("line_id")
    lines_by_id = _line_lookup(detection_result)

    for index, candidate in enumerate(candidates):
        line = lines_by_id.get(candidate["line_id"])
        is_winner = candidate["line_id"] == winner_line_id
        base_color = (0, 170, 255) if is_winner else (130, 130, 130)
        if line is not None:
            x1, y1, x2, y2 = _bbox_i(line.bbox)
            thickness = 3 if is_winner else 1
            cv2.rectangle(annotated, (x1, y1), (x2, y2), base_color, thickness)
            matched_cols = [m["column_key"] for m in candidate["matches"]]
            status = "ACCEPTED (winner)" if is_winner else "rejected (lower score)"
            label = (
                f"cand#{index} L{candidate['line_id']} score={candidate['score']} "
                f"matched={matched_cols} [{status}] :: {candidate['text'][:50]}"
            )
            _compact_label(annotated, label, x1, y1 - 3, base_color, scale=0.4)

            matched_spans = _matched_token_spans(candidate["matches"])
            for token in line.tokens:
                if str(token.text or "").strip() not in matched_spans:
                    cv2.circle(annotated, (int(token.cx), int(token.cy)), 3, (150, 150, 150), 1)

        for match in candidate["matches"]:
            mx1, my1, mx2, my2 = _bbox_i(match["bbox"])
            suspicious = _is_suspicious_short_token(match["matched_text"])
            match_color = (255, 0, 255) if suspicious else COLUMN_COLORS.get(match["column_key"], (0, 150, 255))
            cv2.rectangle(annotated, (mx1, my1), (mx2, my2), match_color, 2)
            tag = "SHORT-TOKEN-SUSPICIOUS " if suspicious else ""
            match_label = f"{tag}{match['column_key']}={match['matched_text']!r} alias={match['matched_alias']!r} score={match['score']}"
            _compact_label(annotated, match_label, mx1, my2 + 12, match_color, scale=0.38)

    draw_text_with_background(
        annotated,
        f"header candidates={len(candidates)} (orange=winner, gray=rejected, magenta=suspicious short-token match)",
        10, 24, (40, 40, 40),
    )
    return annotated


def draw_selected_header_overlay(image, detection_result: dict[str, Any]):
    annotated = draw_detected_columns(image, detection_result, draw_column_bounds=False)
    columns = detection_result.get("columns") or {}
    header_line = detection_result.get("header_line") or {}
    header_bbox = header_line.get("bbox")

    for column_key, data in columns.items():
        color = INFERRED_COLUMN_COLOR if data.get("inferred") else COLUMN_COLORS.get(column_key, (0, 150, 255))
        if data.get("bbox") is not None:
            x1, y1, x2, y2 = _bbox_i(data["bbox"])
        elif header_bbox is not None:
            x1 = x2 = int(data["x_center"])
            y1, y2 = int(header_bbox[1]), int(header_bbox[3])
        else:
            continue
        cv2.rectangle(annotated, (x1 - 2, y1 - 2), (x2 + 2, y2 + 2), color, 4)
        tag = " [INFERRED, needs_review]" if data.get("inferred") else ""
        label = f"{column_key} score={data['score']} x_center={int(data['x_center'])}{tag}"
        _compact_label(annotated, label, x1, y2 + 16, color, scale=0.42)

    missing = [c for c in EXPECTED_COLUMNS if c not in columns]
    inferred_keys = [k for k, v in columns.items() if v.get("inferred")]
    summary = f"Detected: {len(columns)}/{len(EXPECTED_COLUMNS)}"
    if inferred_keys:
        summary += f"   Inferred: {', '.join(inferred_keys)}"
    if missing:
        summary += f"   Missing: {', '.join(missing)}"
    draw_text_with_background(annotated, summary, 10, 24, (0, 0, 220) if missing else (0, 150, 0))

    if header_line.get("composite"):
        draw_text_with_background(
            annotated,
            f"COMPOSITE header: source_line_ids={header_line.get('source_line_ids')} vertical_span={header_line.get('vertical_span')}",
            10, 48, (0, 120, 220),
        )
        offset = 72
    else:
        offset = 48

    direction_meta = detection_result.get("direction_metadata") or {}
    if direction_meta.get("header_direction") == "rtl":
        draw_text_with_background(
            annotated,
            f"RTL header: script={direction_meta.get('header_script')} visual_order_ltr={direction_meta.get('visual_column_order_ltr')}",
            10, offset, (0, 100, 200),
        )
    return annotated


def draw_column_boundaries_overlay(image, detection_result: dict[str, Any]):
    annotated = draw_detected_columns(image, detection_result, draw_column_bounds=False)
    h, w = annotated.shape[:2]
    columns = detection_result.get("columns") or {}
    ambiguous_gaps = detection_result.get("ambiguous_gaps") or []
    header_bottom = 0
    if detection_result.get("header_line"):
        header_bottom = int(detection_result["header_line"]["bbox"][3])

    warnings: list[str] = []
    for column_key, data in columns.items():
        inferred = bool(data.get("inferred"))
        color = INFERRED_COLUMN_COLOR if inferred else COLUMN_COLORS.get(column_key, (0, 150, 255))
        x_min = data.get("x_min_estimated")
        x_max = data.get("x_max_estimated")
        cx = int(data["x_center"])

        region_left = int(x_min) if x_min is not None else 0
        region_right = int(x_max) if x_max is not None else w
        _translucent_rect(annotated, (region_left, header_bottom), (region_right, h - 1), color, alpha=0.22 if inferred else 0.14)

        if x_min is not None:
            cv2.line(annotated, (int(x_min), header_bottom), (int(x_min), h - 1), color, 2)
        else:
            warnings.append(f"{column_key}: unbounded LEFT edge")
        if x_max is not None:
            cv2.line(annotated, (int(x_max), header_bottom), (int(x_max), h - 1), color, 2)
        else:
            warnings.append(f"{column_key}: unbounded RIGHT edge")

        _draw_dashed_line(annotated, (cx, header_bottom), (cx, h - 1), (60, 60, 60), thickness=2)
        _compact_label(annotated, "center guide", cx + 4, header_bottom + 16, (60, 60, 60), scale=0.36)
        tag = " [INFERRED]" if inferred else ""
        _compact_label(
            annotated,
            f"{column_key} [{region_left}-{'inf' if x_max is None else region_right}]{tag}",
            region_left + 4, h - 10, color, scale=0.4,
        )
        if inferred:
            warnings.append(f"INFERRED COLUMN: {column_key} at x_center={cx} (needs_review — geometrically inferred, no OCR match)")

    for gap in ambiguous_gaps:
        gap_min = gap.get("x_min")
        gap_max = gap.get("x_max")
        if gap_min is None or gap_max is None:
            continue
        _translucent_rect(annotated, (int(gap_min), header_bottom), (int(gap_max), h - 1), AMBIGUOUS_GAP_COLOR, alpha=0.30)
        cv2.rectangle(annotated, (int(gap_min), header_bottom), (int(gap_max), h - 1), AMBIGUOUS_GAP_COLOR, 2)
        _compact_label(
            annotated,
            f"AMBIGUOUS GAP between {gap.get('between')} (likely {gap.get('missing_column_guess')}, reason={gap.get('reason')})",
            int(gap_min) + 4, header_bottom + 40, AMBIGUOUS_GAP_COLOR, scale=0.38,
        )
        warnings.append(
            f"AMBIGUOUS GAP: between {gap.get('between')} [{int(gap_min)}-{int(gap_max)}] "
            f"— tokens here are left unassigned, not absorbed by a neighbor"
        )

    for missing in [c for c in EXPECTED_COLUMNS if c not in columns]:
        warnings.append(f"MISSING COLUMN: {missing} (no inference or ambiguous-gap evidence was recorded for it)")

    y = 24
    draw_text_with_background(
        annotated,
        "solid = actual assign_token_to_column boundary; dashed = header-center guide; gold = inferred column; gray = ambiguous gap",
        10, y, (40, 40, 40),
    )
    for warning in warnings:
        y += 22
        draw_text_with_background(annotated, warning, 10, y, (0, 0, 220))
    return annotated


def _row_status(metadata: dict[str, Any]) -> tuple[str, list[str]]:
    if metadata.get("rejected"):
        reasons = metadata.get("row_role_warnings") or [f"row_role={metadata.get('row_role')}"]
        return "rejected", reasons
    review_status = metadata.get("review_status") or "accepted"
    return review_status, metadata.get("validation_warnings") or []


def draw_row_groups_overlay(image, raw_rows: list[RawTableRow], postprocessing_metadata: list[dict[str, Any]]):
    annotated = image.copy()
    for row, metadata in zip(raw_rows, postprocessing_metadata):
        status, reasons = _row_status(metadata)
        color = STATUS_COLORS.get(status, (0, 140, 255))
        x1, y1, x2, y2 = _bbox_i(row.bbox)
        cv2.rectangle(annotated, (x1, y1), (x2, y2), color, 2)
        token_count = sum(len(v) for v in (row.cell_tokens or {}).values())
        cy = (y1 + y2) // 2
        height = y2 - y1
        reason_text = ", ".join(reasons[:3]) if reasons else "-"
        label = f"row {row.row_id} cy={cy} h={height} tokens={token_count} status={status} reason={reason_text}"
        _compact_label(annotated, label, x1, y1 - 3, color, scale=0.4)

    draw_text_with_background(
        annotated,
        f"rows={len(raw_rows)} green=accepted orange=needs_review red=rejected (rejected rows ARE shown)",
        10, 24, (40, 40, 40),
    )
    return annotated


def draw_token_assignments_overlay(image, raw_rows: list[RawTableRow], detection_result: dict[str, Any], all_tokens: list[Any]):
    annotated = image.copy()
    columns = detection_result.get("columns") or {}
    assigned_spans: set[tuple[str, tuple[int, int, int, int]]] = set()

    for row_index, row in enumerate(raw_rows):
        row_x1, row_y1, row_x2, row_y2 = _bbox_i(row.bbox)
        row_center = ((row_x1 + row_x2) // 2, (row_y1 + row_y2) // 2)
        for column_key, token_dicts in (row.cell_tokens or {}).items():
            color = COLUMN_COLORS.get(column_key, (140, 140, 140))
            column_info = columns.get(column_key)
            for token in token_dicts:
                bbox = token.get("bbox")
                if not bbox:
                    continue
                tx1, ty1, tx2, ty2 = _bbox_i(bbox)
                assigned_spans.add((str(token.get("text")), (tx1, ty1, tx2, ty2)))
                cv2.rectangle(annotated, (tx1, ty1), (tx2, ty2), color, 1)
                text = str(token.get("text") or "")
                conf = token.get("confidence")
                conf_text = "n/a" if conf is None else f"{conf:.2f}"
                label = f"row{row.row_id}/{column_key} {text} c={conf_text}"
                _compact_label(annotated, label, tx1, ty1 - 3, color, scale=0.36)

                tcx, tcy = int((tx1 + tx2) / 2), int((ty1 + ty2) / 2)
                if column_info is not None:
                    target = (int(column_info["x_center"]), tcy)
                else:
                    target = row_center
                cv2.line(annotated, (tcx, tcy), target, color, 1)

                is_numeric = text.replace(".", "", 1).replace("-", "", 1).strip().isdigit()
                if is_numeric and column_key == "unit":
                    _compact_label(annotated, "NUMERIC IN UNIT COLUMN", tx1, ty2 + 12, (0, 0, 220), scale=0.4)
                if is_numeric and column_key == "test_name":
                    _compact_label(annotated, "NUMERIC IN TEST_NAME COLUMN", tx1, ty2 + 12, (0, 0, 220), scale=0.4)

        for evidence in (row.merge_metadata or {}).get("ambiguous_field_evidence") or []:
            bbox = evidence.get("bbox")
            if bbox:
                ex1, ey1, ex2, ey2 = _bbox_i(bbox)
                cv2.rectangle(annotated, (ex1, ey1), (ex2, ey2), (0, 255, 255), 2)
                _compact_label(annotated, "AMBIGUOUS ROW ASSIGNMENT", ex1, ey1 - 3, (0, 200, 200), scale=0.38)

    if "result_value" not in columns:
        draw_text_with_background(annotated, "NO result_value COLUMN DETECTED (not even inferred) - see ambiguous gaps", 10, 24, (0, 0, 220))
    elif columns.get("result_value", {}).get("inferred"):
        draw_text_with_background(annotated, "result_value column is INFERRED (needs_review) - not an OCR-matched header word", 10, 24, INFERRED_COLUMN_COLOR)
    else:
        draw_text_with_background(annotated, "token -> column assignment (line points to that column's center)", 10, 24, (40, 40, 40))

    orphan_count = 0
    for token in all_tokens:
        key = (str(token.text), _bbox_i(token.bbox))
        if key not in assigned_spans:
            orphan_count += 1
            x1, y1, x2, y2 = key[1]
            cv2.rectangle(annotated, (x1, y1), (x2, y2), (90, 90, 90), 1)
            cv2.line(annotated, (x1, y1), (x2, y2), (90, 90, 90), 1)
            cv2.line(annotated, (x1, y2), (x2, y1), (90, 90, 90), 1)
            _compact_label(annotated, f"unassigned: {token.text}", x1, y2 + 12, (90, 90, 90), scale=0.36)

    draw_text_with_background(annotated, f"orphaned/unassigned tokens (never placed in any row cell)={orphan_count}", 10, 48, (90, 90, 90))
    return annotated, orphan_count


def draw_final_layout_overlay(image, detection_result: dict[str, Any], raw_rows: list[RawTableRow], postprocessing_metadata: list[dict[str, Any]], orphan_count: int):
    annotated = draw_columns_and_rows(image, detection_result, raw_rows, draw_column_bounds=True, draw_row_boxes=False)

    columns = detection_result.get("columns") or {}
    ambiguous_gaps = detection_result.get("ambiguous_gaps") or []
    h = annotated.shape[0]
    header_bottom = int(detection_result["header_line"]["bbox"][3]) if detection_result.get("header_line") else 0
    for column_key, data in columns.items():
        inferred = bool(data.get("inferred"))
        color = INFERRED_COLUMN_COLOR if inferred else COLUMN_COLORS.get(column_key, (0, 150, 255))
        x_min = data.get("x_min_estimated")
        x_max = data.get("x_max_estimated")
        region_left = int(x_min) if x_min is not None else 0
        region_right = int(x_max) if x_max is not None else annotated.shape[1]
        _translucent_rect(annotated, (region_left, header_bottom), (region_right, h - 1), color, alpha=0.16 if inferred else 0.10)
        cx = int(data["x_center"])
        _draw_dashed_line(annotated, (cx, header_bottom), (cx, h - 1), (60, 60, 60), thickness=1)

    for gap in ambiguous_gaps:
        gap_min, gap_max = gap.get("x_min"), gap.get("x_max")
        if gap_min is None or gap_max is None:
            continue
        _translucent_rect(annotated, (int(gap_min), header_bottom), (int(gap_max), h - 1), AMBIGUOUS_GAP_COLOR, alpha=0.28)

    for row, metadata in zip(raw_rows, postprocessing_metadata):
        status, _ = _row_status(metadata)
        color = STATUS_COLORS.get(status, (0, 140, 255))
        x1, y1, x2, y2 = _bbox_i(row.bbox)
        cv2.rectangle(annotated, (x1, y1), (x2, y2), color, 2)

    missing = [c for c in EXPECTED_COLUMNS if c not in columns]
    inferred_keys = [k for k, v in columns.items() if v.get("inferred")]
    y = 24
    draw_text_with_background(
        annotated,
        f"FINAL LAYOUT  columns={len(columns)}/{len(EXPECTED_COLUMNS)}  rows={len(raw_rows)}  orphan_tokens={orphan_count}  "
        f"inferred={len(inferred_keys)}  ambiguous_gaps={len(ambiguous_gaps)}",
        10, y, (40, 40, 40),
    )
    if inferred_keys:
        y += 22
        draw_text_with_background(annotated, f"INFERRED (gold, needs_review): {', '.join(inferred_keys)}", 10, y, INFERRED_COLUMN_COLOR)
    if missing:
        y += 22
        draw_text_with_background(annotated, f"MISSING COLUMNS: {', '.join(missing)}", 10, y, (0, 0, 220))
    if ambiguous_gaps:
        y += 22
        draw_text_with_background(annotated, f"AMBIGUOUS GAPS (gray, tokens left unassigned): {len(ambiguous_gaps)}", 10, y, AMBIGUOUS_GAP_COLOR)
    return annotated


def _column_boundary_summary(columns: dict[str, Any]) -> dict[str, Any]:
    summary = {}
    for column_key, data in columns.items():
        x_min = data.get("x_min_estimated")
        x_max = data.get("x_max_estimated")
        summary[column_key] = {
            "x_center": data.get("x_center"),
            "x_min_estimated": x_min,
            "x_max_estimated": x_max,
            "unbounded_left": x_min is None,
            "unbounded_right": x_max is None,
        }
    return summary


def _orphaned_tokens(all_tokens: list[Any], raw_rows: list[RawTableRow]) -> list[dict[str, Any]]:
    assigned_spans: set[tuple[str, tuple[int, int, int, int]]] = set()
    for row in raw_rows:
        for token_dicts in (row.cell_tokens or {}).values():
            for token in token_dicts:
                bbox = token.get("bbox")
                if bbox:
                    assigned_spans.add((str(token.get("text")), _bbox_i(bbox)))
    orphaned = []
    for token in all_tokens:
        key = (str(token.text), _bbox_i(token.bbox))
        if key not in assigned_spans:
            orphaned.append(token_to_dict(token))
    return orphaned


def build_layout_debug_json(
    *,
    request_id: str,
    original_filename: str,
    debug_sink: dict[str, Any],
    orphan_count: int,
) -> dict[str, Any]:
    detection_result = debug_sink["detection_result"]
    tokens = debug_sink["tokens"]
    raw_rows = debug_sink["raw_rows"]
    final_rows = debug_sink["final_rows"]
    postprocessing_metadata = debug_sink["postprocessing_metadata"]
    image = debug_sink.get("layout_image")
    columns = detection_result.get("columns") or {}
    missing_columns = [c for c in EXPECTED_COLUMNS if c not in columns]
    inferred_columns = [key for key, data in columns.items() if data.get("inferred")]

    row_status_list = []
    accepted_ids, rejected_ids = [], []
    final_row_ids = {row.row_id for row in final_rows}
    for row, metadata in zip(raw_rows, postprocessing_metadata):
        status, reasons = _row_status(metadata)
        entry = {
            "row_id": row.row_id,
            "status": status,
            "reasons": reasons,
            "in_final_report": row.row_id in final_row_ids,
            "needs_review": status == "needs_review",
        }
        row_status_list.append(entry)
        (rejected_ids if status == "rejected" else accepted_ids).append(row.row_id)

    return {
        "request_id": request_id,
        "original_filename": original_filename,
        "image_width": int(image.shape[1]) if image is not None else None,
        "image_height": int(image.shape[0]) if image is not None else None,
        "preprocessing": {
            "used": debug_sink.get("preprocessing_used"),
            "step": debug_sink.get("preprocessing_step"),
            "ocr_input_path": debug_sink.get("ocr_input_path"),
            "original_input_path": debug_sink.get("original_input_path"),
        },
        "y_tolerance": debug_sink.get("y_tolerance"),
        "min_match_score": debug_sink.get("min_match_score"),
        "ocr_tokens": [token_to_dict(t) for t in tokens],
        "reconstructed_lines": [line_to_dict(l) for l in (detection_result.get("lines") or [])],
        "header_candidates": detection_result.get("candidate_lines") or [],
        "selected_header": detection_result.get("header_line"),
        "header_found": detection_result.get("found"),
        "direction_metadata": detection_result.get("direction_metadata"),
        "detected_columns": columns,
        "missing_columns": missing_columns,
        "inferred_columns": inferred_columns,
        "ambiguous_gaps": detection_result.get("ambiguous_gaps") or [],
        "header_is_composite": bool((detection_result.get("header_line") or {}).get("composite")),
        "header_center_positions": {k: v.get("x_center") for k, v in columns.items()},
        "column_boundaries": _column_boundary_summary(columns),
        "rows": {
            "raw_rows": rows_to_json(raw_rows),
            "row_status": row_status_list,
            "accepted_row_ids": accepted_ids,
            "rejected_row_ids": rejected_ids,
        },
        "orphaned_tokens": _orphaned_tokens(tokens, raw_rows),
        "orphaned_token_count": orphan_count,
        "final_extracted_row_count": len(final_rows),
    }


def generate_layout_debug(
    *,
    request_id: str,
    original_filename: str,
    debug_sink: dict[str, Any],
    output_root: Path,
) -> Path:
    image = debug_sink.get("layout_image")
    if image is None:
        raise ValueError("debug_sink has no layout_image; cannot generate layout debug artifacts.")

    request_dir = Path(output_root) / request_id
    request_dir.mkdir(parents=True, exist_ok=True)

    detection_result = debug_sink["detection_result"]
    tokens = debug_sink["tokens"]
    raw_rows = debug_sink["raw_rows"]
    postprocessing_metadata = debug_sink["postprocessing_metadata"]
    y_tolerance = debug_sink.get("y_tolerance") or 18

    save_image(request_dir / "00_layout_input.png", image)
    save_image(request_dir / "01_ocr_tokens.png", draw_token_overlay(image, tokens))
    save_image(request_dir / "02_reconstructed_lines.png", draw_lines_overlay(image, detection_result, y_tolerance))
    save_image(request_dir / "03_header_candidates.png", draw_header_candidates_overlay(image, detection_result))
    save_image(request_dir / "04_selected_header.png", draw_selected_header_overlay(image, detection_result))
    save_image(request_dir / "05_column_boundaries.png", draw_column_boundaries_overlay(image, detection_result))
    save_image(request_dir / "06_row_groups.png", draw_row_groups_overlay(image, raw_rows, postprocessing_metadata))
    assignments_image, orphan_count = draw_token_assignments_overlay(image, raw_rows, detection_result, tokens)
    save_image(request_dir / "07_token_assignments.png", assignments_image)
    save_image(
        request_dir / "08_final_layout.png",
        draw_final_layout_overlay(image, detection_result, raw_rows, postprocessing_metadata, orphan_count),
    )

    debug_json = build_layout_debug_json(
        request_id=request_id,
        original_filename=original_filename,
        debug_sink=debug_sink,
        orphan_count=orphan_count,
    )
    (request_dir / "layout_debug.json").write_text(
        json.dumps(debug_json, ensure_ascii=False, indent=2, default=str),
        encoding="utf-8",
    )

    return request_dir
