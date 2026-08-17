from __future__ import annotations

from statistics import median
from typing import Any
import re

from core.models import TableLineCandidate
from postprocessing.row_roles import has_meaningful_letters, is_punctuation_or_noise
from utils.geometry import merge_boxes


STRUCTURED_FIELDS = ["result_value", "reference_range", "unit", "flag"]
BLOCKED_ROLES = {"section_heading", "comment", "narrative", "footer", "noise"}
ALIGNMENT_WARNINGS = ["multi_row_token_detected", "field_alignment_suspected"]
AMBIGUOUS_WARNINGS = ["ambiguous_row_assignment", "field_alignment_suspected"]
MONOTONIC_WARNINGS = ["monotonic_order_violation", "field_alignment_suspected"]
CALIBRATION_MIN_CONFIDENCE = 0.5
MIN_CALIBRATION_PAIRS = 2

# A calibrated per-column Y offset that approaches a full row spacing is not
# a real "this column sits N pixels below the test name" calibration — it is
# evidence that most of the calibration tokens actually belong to the next
# physical row. Reject the estimate rather than use it to shift every
# anchor's window into its neighbor's territory (the mechanism behind the
# observed one-row field shifts).
#
# 0.50 was chosen empirically: the largest legitimate per-column offset seen
# (a genuine "this field sits below the test-name baseline" layout, covered
# by tests/unit/test_ocr0062_column_alignment.py's cbc03_shifted_rows fixture)
# has ratio 0.468. The smallest confirmed one-row-shift bug reproduced from a
# real report (en_p03's flag column) has ratio 0.532. 0.50 sits between them.
ONE_ROW_SHIFT_REJECT_RATIO = 0.50


def ordered_unique(values: list[Any]) -> list[Any]:
    result = []
    for value in values:
        if value not in result:
            result.append(value)
    return result


def meaningful_anchor_candidate(candidate: TableLineCandidate) -> bool:
    if candidate.row_role in BLOCKED_ROLES:
        return False
    if not candidate.test_name_raw:
        return False
    if not has_meaningful_letters(candidate.test_name_raw):
        return False
    if is_punctuation_or_noise(candidate.test_name_raw):
        return False
    return True


def robust_median_spacing(centers: list[float], fallback: float) -> float:
    distances = [
        centers[index + 1] - centers[index]
        for index in range(len(centers) - 1)
        if centers[index + 1] > centers[index]
    ]
    if not distances:
        return max(1.0, fallback)
    initial = median(distances)
    filtered = [distance for distance in distances if distance <= max(initial * 2.5, initial + 1.0)]
    return float(median(filtered or distances))


def create_row_anchors(candidates: list[TableLineCandidate]) -> list[dict[str, Any]]:
    anchors = []
    for order, candidate in enumerate(candidate for candidate in candidates if meaningful_anchor_candidate(candidate)):
        name_tokens = candidate.cell_tokens.get("test_name") or []
        anchor_center_y = median([float(token.get("cy", candidate.y_center)) for token in name_tokens]) if name_tokens else float(candidate.y_center)
        anchor_boxes = [token.get("bbox") for token in name_tokens if token.get("bbox")]
        test_name_bbox = merge_boxes(anchor_boxes) if anchor_boxes else list(candidate.bounding_box)
        anchor_height = max(
            1.0,
            median([max(1.0, float(token["bbox"][3]) - float(token["bbox"][1])) for token in name_tokens if token.get("bbox")])
            if name_tokens
            else float(candidate.y_bottom) - float(candidate.y_top),
        )
        anchors.append(
            {
                "anchor_id": f"anchor_{len(anchors):03d}_line_{candidate.line_index}",
                "anchor_order": len(anchors),
                "candidate": candidate,
                "source_line_id": candidate.line_index,
                "test_name_raw": candidate.test_name_raw,
                "test_name_bbox": test_name_bbox,
                "anchor_center_y": float(anchor_center_y),
                "anchor_height": float(anchor_height),
                "original_candidate_order": order,
            }
        )
    anchors = sorted(anchors, key=lambda item: (item["anchor_center_y"], item["source_line_id"]))
    for order, anchor in enumerate(anchors):
        anchor["anchor_order"] = order
    return anchors


def build_row_bands(anchors: list[dict[str, Any]]) -> list[dict[str, Any]]:
    if not anchors:
        return []

    centers = [float(anchor["anchor_center_y"]) for anchor in anchors]
    fallback = median([float(anchor["anchor_height"]) for anchor in anchors]) * 2.0
    spacing = robust_median_spacing(centers, fallback)
    tolerance = max(1.0, spacing * 0.08)

    for index, anchor in enumerate(anchors):
        center = centers[index]
        if index == 0:
            top = center - spacing / 2
        else:
            top = (centers[index - 1] + center) / 2

        if index == len(anchors) - 1:
            bottom = center + spacing / 2
        else:
            bottom = (center + centers[index + 1]) / 2

        anchor["row_band"] = {
            "top": round(top - tolerance, 4),
            "bottom": round(bottom + tolerance, 4),
        }
        anchor["row_spacing_estimate"] = round(spacing, 4)
    return anchors


def vertical_overlap_ratio(token: dict[str, Any], band: dict[str, float]) -> float:
    bbox = token.get("bbox") or []
    if len(bbox) < 4:
        return 0.0
    token_top = float(bbox[1])
    token_bottom = float(bbox[3])
    token_height = max(1.0, token_bottom - token_top)
    overlap = max(0.0, min(token_bottom, band["bottom"]) - max(token_top, band["top"]))
    return overlap / token_height


def token_center_inside_band(token: dict[str, Any], band: dict[str, float]) -> bool:
    cy = float(token.get("cy", 0.0))
    return band["top"] <= cy <= band["bottom"]


def best_anchor_for_token(token: dict[str, Any], anchors: list[dict[str, Any]]) -> dict[str, Any] | None:
    scored = []
    for anchor in anchors:
        band = anchor["row_band"]
        overlap = vertical_overlap_ratio(token, band)
        center_inside = token_center_inside_band(token, band)
        if overlap <= 0 and not center_inside:
            continue
        scored.append(
            (
                -overlap,
                -int(center_inside),
                abs(float(token.get("cy", 0.0)) - float(anchor["anchor_center_y"])),
                int(anchor["anchor_order"]),
                anchor,
            )
        )
    if not scored:
        return None
    return sorted(scored, key=lambda item: item[:4])[0][4]


def source_token_id(token: dict[str, Any], field_name: str) -> str:
    return f"{token.get('line_id')}:{token.get('token_index')}:{field_name}:{token.get('text')}"


def is_allowed_punctuation_token(text: str, field_name: str) -> bool:
    value = str(text or "").strip()
    if not value:
        return False
    if field_name == "unit" and value == "%":
        return True
    if field_name == "result_value" and value in {"<", ">", "<=", ">=", "-", "+", "."}:
        return True
    if field_name == "reference_range" and value in {"<", ">", "<=", ">=", "-", "–", "—", ".", "/"}:
        return True
    return False


def is_punctuation_noise_token(token: dict[str, Any], field_name: str, median_token_height: float | None = None) -> bool:
    text = str(token.get("text") or "").strip()
    if not text:
        return True
    if re.search(r"[A-Za-z0-9\u0600-\u06FF]", text):
        return False
    if is_allowed_punctuation_token(text, field_name):
        return False
    confidence = token.get("confidence")
    bbox = token.get("bbox") or []
    token_height = max(1.0, float(bbox[3]) - float(bbox[1])) if len(bbox) >= 4 else 1.0
    tiny = median_token_height is not None and token_height <= max(2.0, float(median_token_height) * 0.55)
    low_confidence = confidence is None or float(confidence) < 0.5
    return low_confidence or tiny or bool(re.fullmatch(r"[\W_]+", text))


def median_structured_token_height(candidates: list[TableLineCandidate]) -> float:
    heights = [
        max(1.0, float(token["bbox"][3]) - float(token["bbox"][1]))
        for candidate in candidates
        for field_name in STRUCTURED_FIELDS
        for token in candidate.cell_tokens.get(field_name, [])
        if token.get("bbox")
    ]
    return float(median(heights)) if heights else 1.0


def collect_structured_tokens(candidates: list[TableLineCandidate]) -> tuple[list[tuple[str, dict[str, Any]]], list[dict[str, Any]]]:
    tokens = []
    ignored_noise = []
    seen = set()
    median_height = median_structured_token_height(candidates)
    for candidate in candidates:
        for field_name in STRUCTURED_FIELDS:
            for token in candidate.cell_tokens.get(field_name, []):
                token_id = source_token_id(token, field_name)
                if token_id in seen:
                    continue
                seen.add(token_id)
                if is_punctuation_noise_token(token, field_name, median_height):
                    ignored_noise.append(
                        {
                            "token_id": token_id,
                            "field": field_name,
                            "text": token.get("text"),
                            "bbox": token.get("bbox"),
                            "confidence": token.get("confidence"),
                            "assignment_status": "ignored_punctuation_noise",
                        }
                    )
                    candidate.merge_metadata.setdefault("ignored_noise_tokens", [])
                    candidate.merge_metadata["ignored_noise_tokens"].append(ignored_noise[-1])
                    continue
                tokens.append((field_name, token))
    return tokens, ignored_noise


def nearest_preceding_anchor(token: dict[str, Any], anchors: list[dict[str, Any]]) -> dict[str, Any] | None:
    cy = float(token.get("cy", 0.0))
    preceding = [anchor for anchor in anchors if float(anchor["anchor_center_y"]) <= cy]
    if not preceding:
        return None
    return max(preceding, key=lambda anchor: (float(anchor["anchor_center_y"]), -int(anchor["anchor_order"])))


def token_height(token: dict[str, Any]) -> float:
    bbox = token.get("bbox") or []
    if len(bbox) < 4:
        return 1.0
    return max(1.0, float(bbox[3]) - float(bbox[1]))


def estimate_column_alignment(
    anchors: list[dict[str, Any]],
    structured_tokens: list[tuple[str, dict[str, Any]]],
) -> dict[str, dict[str, Any]]:
    centers = [float(anchor["anchor_center_y"]) for anchor in anchors]
    spacing = robust_median_spacing(centers, median([float(anchor["anchor_height"]) for anchor in anchors]) * 2.0)
    median_height = median([float(anchor["anchor_height"]) for anchor in anchors])
    grouped: dict[str, list[float]] = {field_name: [] for field_name in STRUCTURED_FIELDS}

    for field_name, token in structured_tokens:
        if token.get("confidence") is not None and float(token["confidence"]) < CALIBRATION_MIN_CONFIDENCE:
            continue
        if token_height(token) > max(median_height * 1.8, median_height + 4.0):
            continue
        anchor = nearest_preceding_anchor(token, anchors)
        if anchor is None:
            continue
        offset = float(token.get("cy", 0.0)) - float(anchor["anchor_center_y"])
        if offset < -spacing * 0.15 or offset > spacing * 0.72:
            continue
        grouped[field_name].append(offset)

    result = {}
    for field_name in STRUCTURED_FIELDS:
        values = grouped[field_name]
        if len(values) >= MIN_CALIBRATION_PAIRS:
            candidate_offset = float(median(values))
            suspected_shift = abs(candidate_offset) >= spacing * ONE_ROW_SHIFT_REJECT_RATIO
            if suspected_shift:
                result[field_name] = {
                    "estimated_offset_y": 0.0,
                    "calibration_pair_count": len(values),
                    "fallback_used": True,
                    "suspected_one_row_shift": True,
                    "rejected_offset_y": round(candidate_offset, 4),
                }
            else:
                result[field_name] = {
                    "estimated_offset_y": round(candidate_offset, 4),
                    "calibration_pair_count": len(values),
                    "fallback_used": False,
                    "suspected_one_row_shift": False,
                    "rejected_offset_y": None,
                }
        else:
            result[field_name] = {
                "estimated_offset_y": 0.0,
                "calibration_pair_count": len(values),
                "fallback_used": True,
                "suspected_one_row_shift": False,
                "rejected_offset_y": None,
            }
        result[field_name]["row_spacing_estimate"] = round(spacing, 4)
    return result


def field_window(anchor: dict[str, Any], field_name: str, anchors: list[dict[str, Any]], column_alignment: dict[str, dict[str, Any]]) -> dict[str, float]:
    offset = float(column_alignment[field_name]["estimated_offset_y"])
    centers = [float(item["anchor_center_y"]) + offset for item in anchors]
    index = int(anchor["anchor_order"])
    spacing = robust_median_spacing(centers, float(anchor.get("row_spacing_estimate") or anchor["anchor_height"] * 2.0))
    tolerance = max(1.0, spacing * 0.08, float(anchor["anchor_height"]) * 0.35)

    if index == 0:
        top = centers[index] - spacing / 2
    else:
        top = (centers[index - 1] + centers[index]) / 2

    if index == len(anchors) - 1:
        bottom = centers[index] + spacing / 2
    else:
        bottom = (centers[index] + centers[index + 1]) / 2

    return {"top": round(top - tolerance, 4), "bottom": round(bottom + tolerance, 4), "expected_center_y": round(centers[index], 4)}


def best_anchor_for_field_token(
    field_name: str,
    token: dict[str, Any],
    anchors: list[dict[str, Any]],
    column_alignment: dict[str, dict[str, Any]],
) -> tuple[dict[str, Any] | None, dict[str, Any]]:
    row_spacing_estimate = float(anchors[0].get("row_spacing_estimate") or 1.0) if anchors else 1.0
    calibrated_offset = float((column_alignment.get(field_name) or {}).get("estimated_offset_y", 0.0))
    base_diagnostic = {
        "field": field_name,
        "token_id": None,
        "token_text": token.get("text"),
        "original_line_id": token.get("line_id"),
        "token_center_y": round(float(token.get("cy", 0.0)), 4),
        "calibrated_offset_y": calibrated_offset,
    }

    scored = []
    for anchor in anchors:
        window = field_window(anchor, field_name, anchors, column_alignment)
        overlap = vertical_overlap_ratio(token, window)
        center_inside = token_center_inside_band(token, window)
        distance = abs(float(token.get("cy", 0.0)) - float(window["expected_center_y"]))
        if overlap <= 0 and not center_inside:
            continue
        assignment_score = round(overlap - (distance / max(1.0, row_spacing_estimate)) * 0.5, 4)
        scored.append(
            {
                "anchor": anchor,
                "window": window,
                "overlap_ratio": round(overlap, 4),
                "center_inside_window": center_inside,
                "distance_to_expected_center": round(distance, 4),
                "assignment_score": assignment_score,
                "score_key": (-overlap, -int(center_inside), distance, int(anchor["anchor_order"])),
            }
        )

    if not scored:
        return None, {
            **base_diagnostic,
            "assignment_status": "unassigned",
            "rejection_reason": "no_geometric_owner",
            "selected_anchor_id": None,
            "row_band": None,
            "assignment_score": None,
            "candidate_scores": [],
        }

    scored = sorted(scored, key=lambda item: item["score_key"])
    best = scored[0]
    diagnostic = {
        **base_diagnostic,
        "selected_anchor_id": best["anchor"]["anchor_id"],
        "distance_to_expected_center": best["distance_to_expected_center"],
        "overlap_ratio": best["overlap_ratio"],
        "assignment_score": best["assignment_score"],
        "row_band": dict(best["window"]),
        "assignment_status": "trusted",
        "rejection_reason": None,
        "candidate_scores": [
            {
                "anchor_id": item["anchor"]["anchor_id"],
                "distance_to_expected_center": item["distance_to_expected_center"],
                "overlap_ratio": item["overlap_ratio"],
                "center_inside_window": item["center_inside_window"],
                "assignment_score": item["assignment_score"],
                "row_band": dict(item["window"]),
            }
            for item in scored[:3]
        ],
    }
    if len(scored) > 1:
        second = scored[1]
        distance_delta = abs(best["distance_to_expected_center"] - second["distance_to_expected_center"])
        overlap_delta = abs(best["overlap_ratio"] - second["overlap_ratio"])
        if best["overlap_ratio"] > 0 and second["overlap_ratio"] > 0 and distance_delta <= max(1.0, token_height(token) * 0.2) and overlap_delta <= 0.05:
            diagnostic["assignment_status"] = "ambiguous"
            diagnostic["rejection_reason"] = "ambiguous_row_assignment"
            diagnostic["ambiguous_anchor_ids"] = [best["anchor"]["anchor_id"], second["anchor"]["anchor_id"]]
            return None, diagnostic
    return best["anchor"], diagnostic


def rebuild_candidate_field(candidate: TableLineCandidate, field_name: str) -> None:
    text = " ".join(
        str(token.get("text") or "").strip()
        for token in candidate.cell_tokens.get(field_name, [])
        if str(token.get("text") or "").strip()
    ).strip()
    candidate.cells[field_name] = text if text else None
    setattr(candidate, f"{field_name}_raw", candidate.cells[field_name])


def all_candidate_evidence(candidates: list[TableLineCandidate]) -> list[dict[str, Any]]:
    evidence = []
    for candidate in candidates:
        for item in candidate.merge_metadata.get("multi_row_evidence") or []:
            if item not in evidence:
                evidence.append(item)
    return evidence


def evidence_intersects_anchor(evidence: dict[str, Any], anchor: dict[str, Any]) -> bool:
    bbox = evidence.get("bbox") or []
    if len(bbox) < 4:
        return False
    band = anchor["row_band"]
    return max(0.0, min(float(bbox[3]), band["bottom"]) - max(float(bbox[1]), band["top"])) > 0


def apply_multi_row_evidence_to_anchors(candidates: list[TableLineCandidate], anchors: list[dict[str, Any]]) -> int:
    evidence_items = all_candidate_evidence(candidates)
    count = 0
    for evidence in evidence_items:
        evidence_id = source_token_id(evidence, evidence.get("original_assigned_field") or "multi_row")
        for anchor in anchors:
            if not evidence_intersects_anchor(evidence, anchor):
                continue
            candidate = anchor["candidate"]
            metadata = candidate.merge_metadata
            metadata["alignment_warnings"] = ordered_unique(list(metadata.get("alignment_warnings") or []) + ALIGNMENT_WARNINGS)
            metadata["multi_row_evidence"] = ordered_unique(list(metadata.get("multi_row_evidence") or []) + [evidence])
            metadata.setdefault("alignment_unassigned_multi_row_token_ids", [])
            metadata["alignment_unassigned_multi_row_token_ids"] = ordered_unique(
                list(metadata["alignment_unassigned_multi_row_token_ids"]) + [evidence_id]
            )
            count += 1
    return count


def add_field_rejection_evidence(
    anchors: list[dict[str, Any]],
    token: dict[str, Any],
    field_name: str,
    diagnostic: dict[str, Any],
    anchor_ids: list[str],
    warnings: list[str],
) -> None:
    evidence = {
        "token_id": source_token_id(token, field_name),
        "field": field_name,
        "text": token.get("text"),
        "bbox": token.get("bbox"),
        "confidence": token.get("confidence"),
        "assignment_status": diagnostic.get("assignment_status"),
        "rejection_reason": diagnostic.get("rejection_reason"),
        "candidate_scores": diagnostic.get("candidate_scores", []),
        "warnings": list(warnings),
    }
    target_ids = set(anchor_ids)
    for anchor in anchors:
        if anchor["anchor_id"] not in target_ids:
            continue
        candidate = anchor["candidate"]
        candidate.merge_metadata["alignment_warnings"] = ordered_unique(list(candidate.merge_metadata.get("alignment_warnings") or []) + warnings)
        candidate.merge_metadata.setdefault("ambiguous_field_evidence", [])
        candidate.merge_metadata["ambiguous_field_evidence"] = ordered_unique(list(candidate.merge_metadata["ambiguous_field_evidence"]) + [evidence])


def add_ambiguous_evidence(anchors: list[dict[str, Any]], token: dict[str, Any], field_name: str, diagnostic: dict[str, Any]) -> None:
    add_field_rejection_evidence(
        anchors,
        token,
        field_name,
        diagnostic,
        diagnostic.get("ambiguous_anchor_ids") or [],
        AMBIGUOUS_WARNINGS,
    )


def add_monotonic_violation_evidence(anchors: list[dict[str, Any]], token: dict[str, Any], field_name: str, diagnostic: dict[str, Any], anchor_id: str) -> None:
    add_field_rejection_evidence(anchors, token, field_name, diagnostic, [anchor_id], MONOTONIC_WARNINGS)


def enforce_monotonic_field_order(provisional_assignments: list[dict[str, Any]]) -> None:
    by_field: dict[str, list[dict[str, Any]]] = {}
    for item in provisional_assignments:
        by_field.setdefault(item["field_name"], []).append(item)

    for items in by_field.values():
        ordered = sorted(items, key=lambda item: float(item["token"].get("cy", 0.0)))
        max_order_so_far = -1
        for item in ordered:
            anchor_order = int(item["anchor"]["anchor_order"])
            if anchor_order < max_order_so_far:
                item["rejected"] = True
                item["diagnostic"]["assignment_status"] = "rejected"
                item["diagnostic"]["rejection_reason"] = "monotonic_order_violation"
                continue
            max_order_so_far = anchor_order


def clear_anchor_structured_fields(anchors: list[dict[str, Any]]) -> None:
    for anchor in anchors:
        candidate = anchor["candidate"]
        for field_name in STRUCTURED_FIELDS:
            candidate.cell_tokens[field_name] = []
            candidate.cells[field_name] = None
            setattr(candidate, f"{field_name}_raw", None)


def apply_anchored_row_reconstruction(candidates: list[TableLineCandidate]) -> dict[str, Any]:
    anchors = build_row_bands(create_row_anchors(candidates))
    if not anchors:
        return {
            "anchor_count": 0,
            "partial_row_count": 0,
            "multi_row_evidence_count": 0,
            "prevented_cross_row_assignment_count": 0,
        }

    structured_tokens, ignored_noise_tokens = collect_structured_tokens(candidates)
    column_alignment = estimate_column_alignment(anchors, structured_tokens)
    clear_anchor_structured_fields(anchors)
    assigned_token_ids = []
    assignment_diagnostics = []
    ambiguous_assignment_count = 0
    monotonic_violation_count = 0
    provisional_assignments = []

    for field_name, token in structured_tokens:
        anchor, diagnostic = best_anchor_for_field_token(field_name, token, anchors, column_alignment)
        diagnostic = {
            **diagnostic,
            "token_id": source_token_id(token, field_name),
            "token_text": token.get("text"),
        }
        assignment_diagnostics.append(diagnostic)
        if diagnostic.get("assignment_status") == "ambiguous":
            ambiguous_assignment_count += 1
            add_ambiguous_evidence(anchors, token, field_name, diagnostic)
            continue
        if anchor is None:
            continue
        provisional_assignments.append(
            {
                "field_name": field_name,
                "token": token,
                "anchor": anchor,
                "diagnostic": diagnostic,
                "rejected": False,
            }
        )

    # Requirement 9: a field's tokens must preserve monotonic top-to-bottom
    # anchor order. A token assigned to an earlier anchor than a token above
    # it (by cy) is evidence the calibrated window mis-owns it — reject that
    # single token rather than trusting a geometrically inconsistent order.
    enforce_monotonic_field_order(provisional_assignments)

    for item in provisional_assignments:
        field_name = item["field_name"]
        token = item["token"]
        anchor = item["anchor"]
        diagnostic = item["diagnostic"]
        if item["rejected"]:
            monotonic_violation_count += 1
            add_monotonic_violation_evidence(anchors, token, field_name, diagnostic, anchor["anchor_id"])
            continue
        candidate = anchor["candidate"]
        candidate.cell_tokens.setdefault(field_name, [])
        candidate.cell_tokens[field_name].append(token)
        assigned_token_ids.append(source_token_id(token, field_name))

    for anchor in anchors:
        candidate = anchor["candidate"]
        source_boxes = [candidate.bounding_box]
        assigned_ids = []
        for field_name in STRUCTURED_FIELDS:
            candidate.cell_tokens[field_name] = sorted(
                candidate.cell_tokens.get(field_name, []),
                key=lambda token: (float(token.get("cy", 0.0)), float(token.get("cx", 0.0)), str(token.get("text") or "")),
            )
            rebuild_candidate_field(candidate, field_name)
            source_boxes.extend(token["bbox"] for token in candidate.cell_tokens[field_name] if token.get("bbox"))
            assigned_ids.extend(source_token_id(token, field_name) for token in candidate.cell_tokens[field_name])
        candidate.bounding_box = merge_boxes(source_boxes)
        candidate.y_top = float(candidate.bounding_box[1])
        candidate.y_bottom = float(candidate.bounding_box[3])

        anchor["assigned_source_token_ids"] = assigned_ids

    evidence_assignment_count = apply_multi_row_evidence_to_anchors(candidates, anchors)

    partial_count = 0
    for anchor in anchors:
        candidate = anchor["candidate"]
        has_result = bool(candidate.result_value_raw)
        has_support = any(bool(candidate.cells.get(field)) for field in ["unit", "reference_range", "flag"])
        has_evidence = bool(candidate.merge_metadata.get("multi_row_evidence"))
        status = "complete" if has_result else "partial"
        if status == "partial" and (has_support or has_evidence):
            partial_count += 1

        candidate.merge_metadata["alignment"] = {
            "anchor_id": anchor["anchor_id"],
            "anchor_center_y": anchor["anchor_center_y"],
            "row_band": dict(anchor["row_band"]),
            "assigned_source_token_ids": anchor.get("assigned_source_token_ids", []),
            "unassigned_multi_row_token_ids": list(candidate.merge_metadata.get("alignment_unassigned_multi_row_token_ids") or []),
            "source_line_ids": [candidate.line_index],
            "status": status,
            "column_alignment": column_alignment,
            "token_assignment_diagnostics": [
                item for item in assignment_diagnostics if item.get("selected_anchor_id") == anchor["anchor_id"]
            ],
            "ambiguous_field_evidence": list(candidate.merge_metadata.get("ambiguous_field_evidence") or []),
            "ignored_noise_tokens": list(candidate.merge_metadata.get("ignored_noise_tokens") or []),
        }

    return {
        "anchor_count": len(anchors),
        "partial_row_count": partial_count,
        "multi_row_evidence_count": len(all_candidate_evidence(candidates)),
        "prevented_cross_row_assignment_count": evidence_assignment_count,
        "ambiguous_assignment_count": ambiguous_assignment_count,
        "monotonic_violation_count": monotonic_violation_count,
        "ignored_noise_token_count": len(ignored_noise_tokens),
        "ignored_noise_tokens": ignored_noise_tokens,
        "column_alignment": column_alignment,
        "token_assignment_diagnostics": assignment_diagnostics,
    }
