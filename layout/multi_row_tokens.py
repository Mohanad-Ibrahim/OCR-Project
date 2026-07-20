from __future__ import annotations

from statistics import median
from typing import Any

from core.models import TableLineCandidate


STRUCTURED_FIELDS = ["result_value", "reference_range", "unit", "flag"]
MULTI_ROW_WARNINGS = ["multi_row_token_detected", "field_alignment_suspected"]


def estimate_row_height(candidates: list[TableLineCandidate]) -> float:
    heights = [
        max(1.0, float(candidate.y_bottom) - float(candidate.y_top))
        for candidate in candidates
        if candidate.y_bottom is not None and candidate.y_top is not None
    ]
    if not heights:
        return 1.0

    initial = median(heights)
    filtered = [height for height in heights if height <= max(initial * 2.5, initial + 1.0)]
    if not filtered:
        return float(initial)
    return float(median(filtered))


def intersected_row_indices(token: dict[str, Any], candidates: list[TableLineCandidate]) -> list[int]:
    bbox = token.get("bbox") or []
    if len(bbox) < 4:
        return []

    y_top = float(bbox[1])
    y_bottom = float(bbox[3])
    return [
        candidate.line_index
        for candidate in candidates
        if y_top <= float(candidate.y_center) <= y_bottom
    ]


def is_multi_row_token(
    token: dict[str, Any],
    candidates: list[TableLineCandidate],
    *,
    row_height: float | None = None,
) -> tuple[bool, dict[str, Any]]:
    bbox = token.get("bbox") or []
    if len(bbox) < 4:
        return False, {}

    effective_row_height = max(1.0, float(row_height if row_height is not None else estimate_row_height(candidates)))
    token_height = max(1.0, float(bbox[3]) - float(bbox[1]))
    rows = intersected_row_indices(token, candidates)
    vertical_span_ratio = round(token_height / effective_row_height, 4)

    evidence = {
        "text": token.get("text"),
        "bbox": list(bbox),
        "confidence": token.get("confidence"),
        "line_id": token.get("line_id"),
        "token_index": token.get("token_index"),
        "row_overlap_count": len(rows),
        "intersected_line_indices": rows,
        "vertical_span_ratio": vertical_span_ratio,
    }
    return len(rows) >= 2 and vertical_span_ratio >= 1.5, evidence


def ordered_unique(values: list[str]) -> list[str]:
    return list(dict.fromkeys(values))


def rebuild_candidate_field(candidate: TableLineCandidate, field_name: str) -> None:
    text = " ".join(
        str(token.get("text") or "").strip()
        for token in candidate.cell_tokens.get(field_name, [])
        if str(token.get("text") or "").strip()
    ).strip()
    candidate.cells[field_name] = text if text else None
    setattr(candidate, f"{field_name}_raw", candidate.cells[field_name])


def add_alignment_warning(candidate: TableLineCandidate, evidence: dict[str, Any]) -> None:
    metadata = candidate.merge_metadata
    metadata["alignment_warnings"] = ordered_unique(list(metadata.get("alignment_warnings") or []) + MULTI_ROW_WARNINGS)
    metadata.setdefault("multi_row_evidence", [])
    if evidence not in metadata["multi_row_evidence"]:
        metadata["multi_row_evidence"].append(evidence)


def apply_multi_row_token_safety(candidates: list[TableLineCandidate]) -> dict[str, Any]:
    row_height = estimate_row_height(candidates)
    multi_row_token_count = 0

    for candidate in candidates:
        for field_name in STRUCTURED_FIELDS:
            safe_tokens = []
            changed = False
            for token in candidate.cell_tokens.get(field_name, []):
                detected, evidence = is_multi_row_token(token, candidates, row_height=row_height)
                if not detected:
                    safe_tokens.append(token)
                    continue

                changed = True
                multi_row_token_count += 1
                evidence = {
                    **evidence,
                    "original_assigned_field": field_name,
                    "assignment_status": "unassigned_multi_row_evidence",
                    "warnings": list(MULTI_ROW_WARNINGS),
                }
                for affected in candidates:
                    if affected.line_index in evidence["intersected_line_indices"]:
                        add_alignment_warning(affected, evidence)

            if changed:
                candidate.cell_tokens[field_name] = safe_tokens
                rebuild_candidate_field(candidate, field_name)

    return {
        "row_height_estimate": row_height,
        "multi_row_token_count": multi_row_token_count,
    }
