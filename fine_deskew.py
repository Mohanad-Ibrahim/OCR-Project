from __future__ import annotations

import json
import math
import re
from pathlib import Path
from typing import Any

import cv2
import numpy as np

from io_utils.image_io import save_image
from preprocessing import resize_to_max_side


WHITE_BORDER = (255, 255, 255)


def _normalize_angle(angle_degrees: float) -> float:
    if angle_degrees > 90:
        angle_degrees -= 180
    elif angle_degrees <= -90:
        angle_degrees += 180
    return angle_degrees


def estimate_skew_angle(
    image: np.ndarray,
    *,
    max_candidate_angle: float,
    min_lines: int,
    min_line_length_ratio: float = 0.10,
) -> dict[str, Any]:
    """Estimate fine rotational skew from near-horizontal printed table lines only.

    Does not require visible paper corners/edges. Uses HoughLinesP on a Canny
    edge image, keeps lines within +/-max_candidate_angle of horizontal and
    long enough relative to image width, and returns the MEDIAN of accepted
    line angles (never the mean).
    """
    gray = cv2.cvtColor(image, cv2.COLOR_BGR2GRAY) if image.ndim == 3 else image.copy()
    gray = cv2.equalizeHist(gray)
    edges = cv2.Canny(gray, 50, 150, apertureSize=3)

    height, width = gray.shape[:2]
    min_length = max(20.0, width * min_line_length_ratio)

    raw_lines = cv2.HoughLinesP(
        edges,
        1,
        np.pi / 180,
        threshold=80,
        minLineLength=int(min_length),
        maxLineGap=10,
    )

    candidates: list[dict[str, Any]] = []
    accepted: list[dict[str, Any]] = []

    if raw_lines is not None:
        for line in raw_lines:
            x1, y1, x2, y2 = [int(v) for v in line[0]]
            length = float(math.hypot(x2 - x1, y2 - y1))
            angle = _normalize_angle(math.degrees(math.atan2(y2 - y1, x2 - x1)))
            record = {"angle": round(angle, 4), "length": round(length, 2), "coords": [x1, y1, x2, y2]}
            candidates.append(record)
            if length < min_length:
                continue
            if abs(angle) > max_candidate_angle:
                continue
            accepted.append(record)

    result = {
        "candidate_count": len(candidates),
        "accepted_count": len(accepted),
        "accepted_angles": [a["angle"] for a in accepted],
        "candidates": candidates,
        "accepted": accepted,
        "edges_image": edges,
        "estimated_angle": None,
    }

    if len(accepted) < min_lines:
        return result

    result["estimated_angle"] = float(np.median([a["angle"] for a in accepted]))
    return result


def rotate_with_expanded_canvas(image: np.ndarray, angle_degrees: float) -> tuple[np.ndarray, np.ndarray, tuple[int, int]]:
    """Rotate image by angle_degrees (cv2 convention) onto a larger white canvas
    so no content is clipped. Returns (rotated_image, transform_matrix, (new_w, new_h))."""
    height, width = image.shape[:2]
    center = (width / 2.0, height / 2.0)
    matrix = cv2.getRotationMatrix2D(center, angle_degrees, 1.0)

    cos = abs(matrix[0, 0])
    sin = abs(matrix[0, 1])
    new_width = int(round(height * sin + width * cos))
    new_height = int(round(height * cos + width * sin))

    matrix[0, 2] += (new_width / 2.0) - center[0]
    matrix[1, 2] += (new_height / 2.0) - center[1]

    rotated = cv2.warpAffine(
        image,
        matrix,
        (new_width, new_height),
        flags=cv2.INTER_LINEAR,
        borderMode=cv2.BORDER_CONSTANT,
        borderValue=WHITE_BORDER,
    )
    return rotated, matrix, (new_width, new_height)


def _fallback_result(image: np.ndarray, status: str, reason: str | None = None) -> dict[str, Any]:
    height, width = image.shape[:2]
    return {
        "status": status,
        "rejection_reason": reason,
        "estimated_angle": None,
        "applied_rotation": 0.0,
        "residual_angle": None,
        "absolute_improvement": None,
        "relative_improvement": None,
        "geometric_acceptance_reason": None,
        "candidate_count": 0,
        "accepted_line_count": 0,
        "accepted_angles_before": [],
        "accepted_angles_after": [],
        "correction_applied": False,
        "correction_accepted": False,
        "before_image": image,
        "candidate_image": None,
        "final_image": image,
        "before_hough": None,
        "after_hough": None,
        "input_width": width,
        "input_height": height,
        "output_width": width,
        "output_height": height,
        "deskewed_token_count": None,
        "fallback_token_count": None,
        "deskew_candidate_rejected_by_ocr": False,
        "fallback_attempted": False,
        "fallback_succeeded": False,
        "selected_ocr_input": None,
        "final_deskew_status": None,
    }


EPSILON = 1e-6


def apply_fine_deskew(
    image: np.ndarray,
    *,
    min_angle: float,
    max_angle: float,
    min_lines: int,
    min_absolute_improvement: float = 0.50,
    min_relative_improvement: float = 0.30,
    target_residual: float = 0.75,
) -> dict[str, Any]:
    """Estimate and, if warranted, apply a fine rotational correction.

    Never raises. Always returns a dict with a "final_image" that is safe to
    feed into OCR: either the corrected image (status == "corrected") or the
    original input image (any other status).
    """
    try:
        height, width = image.shape[:2]
        # Detection window is intentionally wider than max_angle so that an
        # out-of-range skew can actually be *measured* (and correctly reported
        # as angle_out_of_range) instead of being silently filtered out of the
        # Hough candidates before it can ever be compared against max_angle.
        detection_window = max_angle + 10.0
        before = estimate_skew_angle(image, max_candidate_angle=detection_window, min_lines=min_lines)

        result: dict[str, Any] = {
            "status": None,
            "rejection_reason": None,
            "estimated_angle": before["estimated_angle"],
            "applied_rotation": 0.0,
            "residual_angle": None,
            "absolute_improvement": None,
            "relative_improvement": None,
            "geometric_acceptance_reason": None,
            "candidate_count": before["candidate_count"],
            "accepted_line_count": before["accepted_count"],
            "accepted_angles_before": before["accepted_angles"],
            "accepted_angles_after": [],
            "correction_applied": False,
            "correction_accepted": False,
            "before_image": image,
            "candidate_image": None,
            "final_image": image,
            "before_hough": before,
            "after_hough": None,
            "input_width": width,
            "input_height": height,
            "output_width": width,
            "output_height": height,
            # Populated later by the caller (pipeline.py) only when a
            # geometrically accepted candidate is actually tried against OCR.
            "deskewed_token_count": None,
            "fallback_token_count": None,
            "deskew_candidate_rejected_by_ocr": False,
            "fallback_attempted": False,
            "fallback_succeeded": False,
            "selected_ocr_input": None,
            "final_deskew_status": None,
        }

        if before["estimated_angle"] is None:
            result["status"] = "insufficient_evidence"
            result["rejection_reason"] = (
                f"only {before['accepted_count']} accepted horizontal line(s) found; "
                f"{min_lines} required"
            )
            return result

        estimated_angle = before["estimated_angle"]

        if abs(estimated_angle) < min_angle:
            result["status"] = "unchanged_already_straight"
            return result

        if abs(estimated_angle) > max_angle:
            result["status"] = "angle_out_of_range"
            result["rejection_reason"] = (
                f"estimated angle {estimated_angle:.3f} exceeds max_angle {max_angle}; "
                "coarse orientation or stronger perspective handling may be needed"
            )
            return result

        # cv2.getRotationMatrix2D treats a positive angle as counter-clockwise
        # (image, y-down coordinates). A line tilted clockwise on the page
        # (right end lower) yields a positive atan2(dy, dx) measurement, and
        # undoing a clockwise tilt requires a counter-clockwise (positive)
        # cv2 rotation — i.e. the SAME sign as the measured angle, which is
        # what "rotate by the opposite angle" means in visual/semantic terms.
        apply_angle = estimated_angle
        rotated, _matrix, (new_w, new_h) = rotate_with_expanded_canvas(image, apply_angle)
        # Canvas expansion (to avoid clipping) can push dimensions back above
        # the pipeline's existing OCR working-image limit (preprocessing.py's
        # resize_to_max_side, already applied once before fine deskew runs).
        # Re-apply the SAME existing clamp so the corrected image still
        # respects the resolution ceiling the rest of the pipeline assumes.
        rotated = resize_to_max_side(rotated)
        new_h, new_w = rotated.shape[:2]
        result["applied_rotation"] = apply_angle
        result["candidate_image"] = rotated
        result["correction_applied"] = True

        after = estimate_skew_angle(rotated, max_candidate_angle=detection_window, min_lines=min_lines)
        result["after_hough"] = after
        result["accepted_angles_after"] = after["accepted_angles"]

        residual_angle = after["estimated_angle"]
        if residual_angle is None:
            residual_angle = estimated_angle
        result["residual_angle"] = residual_angle

        absolute_improvement = abs(estimated_angle) - abs(residual_angle)
        relative_improvement = absolute_improvement / max(abs(estimated_angle), EPSILON)
        result["absolute_improvement"] = round(absolute_improvement, 4)
        result["relative_improvement"] = round(relative_improvement, 4)

        improved = absolute_improvement > 0
        enough_lines_remain = after["accepted_count"] >= min_lines
        # rotate_with_expanded_canvas never clips by construction, and the
        # subsequent resize_to_max_side clamp is a uniform, non-cropping
        # scale, so plausibility here just guards against a degenerate
        # (zero-area) result rather than requiring size growth (i.e. "no
        # strong content clipping" is a structural guarantee, not a
        # size-growth heuristic).
        no_clipping_detected = new_w > 0 and new_h > 0

        reached_target_residual = abs(residual_angle) <= target_residual
        meaningful_improvement = (
            absolute_improvement >= min_absolute_improvement
            and relative_improvement >= min_relative_improvement
        )

        if improved and enough_lines_remain and no_clipping_detected and (reached_target_residual or meaningful_improvement):
            result["status"] = "corrected"
            result["correction_accepted"] = True
            result["output_width"], result["output_height"] = new_w, new_h
            result["final_image"] = rotated
            result["geometric_acceptance_reason"] = (
                "residual_within_target" if reached_target_residual else "meaningful_absolute_and_relative_improvement"
            )
        else:
            reasons = []
            if not improved:
                reasons.append("residual_not_improved")
            if not enough_lines_remain:
                reasons.append("insufficient_lines_after_rotation")
            if not no_clipping_detected:
                reasons.append("implausible_output_dimensions")
            if improved and enough_lines_remain and no_clipping_detected and not (reached_target_residual or meaningful_improvement):
                reasons.append("insignificant_improvement")
            result["status"] = "rejected_no_improvement"
            result["rejection_reason"] = ",".join(reasons)
            result["geometric_acceptance_reason"] = "rejected_" + ",".join(reasons)
            result["final_image"] = image

        return result

    except Exception as exc:  # deskew must never break OCR
        fallback = _fallback_result(image, "failed_fallback_to_original", f"{type(exc).__name__}: {exc}")
        return fallback


def _fmt_angle(value: float | None) -> str:
    return "n/a" if value is None else f"{value:.3f}"


def _put_banner(image: np.ndarray, lines: list[str]) -> None:
    y = 26
    for text in lines:
        (tw, th), baseline = cv2.getTextSize(text, cv2.FONT_HERSHEY_SIMPLEX, 0.6, 2)
        cv2.rectangle(image, (5, y - th - 6), (5 + tw + 6, y + baseline + 2), (255, 255, 255), -1)
        cv2.putText(image, text, (8, y), cv2.FONT_HERSHEY_SIMPLEX, 0.6, (0, 0, 0), 2, cv2.LINE_AA)
        y += th + 14


def _draw_hough_overlay(image: np.ndarray, hough_result: dict[str, Any], banner_lines: list[str]) -> np.ndarray:
    vis = image.copy()
    accepted_coords = {tuple(a["coords"]) for a in hough_result["accepted"]}
    for candidate in hough_result["candidates"]:
        coords = tuple(candidate["coords"])
        color = (0, 190, 0) if coords in accepted_coords else (0, 0, 220)
        x1, y1, x2, y2 = coords
        cv2.line(vis, (x1, y1), (x2, y2), color, 2)
    _put_banner(vis, banner_lines)
    return vis


def _side_by_side(before: np.ndarray, after: np.ndarray, status: str) -> np.ndarray:
    height = max(before.shape[0], after.shape[0])

    def pad(img: np.ndarray) -> np.ndarray:
        canvas = np.full((height, img.shape[1], 3), 255, dtype=np.uint8)
        canvas[: img.shape[0], : img.shape[1]] = img
        return canvas

    combined = np.hstack([pad(before), np.full((height, 6, 3), 0, dtype=np.uint8), pad(after)])
    _put_banner(combined, [f"before (left) | after (right)  status={status}"])
    return combined


def _safe_stem(name: str) -> str:
    stem = Path(name or "upload").stem
    stem = re.sub(r"[^A-Za-z0-9._-]+", "_", stem).strip("._")
    return (stem or "upload")[:80]


def build_deskew_metadata(
    *,
    request_id: str,
    original_filename: str,
    deskew_result: dict[str, Any],
    corrected_artifact: str | None,
) -> dict[str, Any]:
    return {
        "request_id": request_id,
        "original_filename": original_filename,
        "input_width": deskew_result["input_width"],
        "input_height": deskew_result["input_height"],
        "hough_candidate_count": deskew_result["candidate_count"],
        "accepted_horizontal_line_count": deskew_result["accepted_line_count"],
        "accepted_line_angles": deskew_result["accepted_angles_before"],
        "original_angle": deskew_result["estimated_angle"],
        "estimated_original_skew_angle": deskew_result["estimated_angle"],
        "applied_rotation_angle": deskew_result["applied_rotation"],
        "residual_angle": deskew_result["residual_angle"],
        "residual_skew_angle": deskew_result["residual_angle"],
        "accepted_line_angles_after": deskew_result["accepted_angles_after"],
        "absolute_improvement": deskew_result.get("absolute_improvement"),
        "relative_improvement": deskew_result.get("relative_improvement"),
        "geometric_acceptance_reason": deskew_result.get("geometric_acceptance_reason"),
        "correction_applied": deskew_result["correction_applied"],
        "correction_accepted": deskew_result["correction_accepted"],
        "deskew_status": deskew_result["status"],
        "rejection_reason": deskew_result["rejection_reason"],
        "output_width": deskew_result["output_width"],
        "output_height": deskew_result["output_height"],
        "deskewed_token_count": deskew_result.get("deskewed_token_count"),
        "fallback_token_count": deskew_result.get("fallback_token_count"),
        "deskew_candidate_rejected_by_ocr": deskew_result.get("deskew_candidate_rejected_by_ocr", False),
        "fallback_attempted": deskew_result.get("fallback_attempted", False),
        "fallback_succeeded": deskew_result.get("fallback_succeeded", False),
        "selected_ocr_input": deskew_result.get("selected_ocr_input"),
        "final_deskew_status": deskew_result.get("final_deskew_status") or deskew_result["status"],
        "final_ocr_input_artifact": corrected_artifact,
    }


def save_fine_deskew_artifacts(
    *,
    request_id: str,
    original_filename: str,
    deskew_result: dict[str, Any],
    output_root: Path,
) -> dict[str, str]:
    """Persist corrected/debug/review artifacts for one request.

    A failure here must never propagate as an OCR failure; callers wrap this
    in try/except. Returns a dict of safe, relative artifact paths.
    """
    output_root = Path(output_root)
    corrected_dir = output_root / "corrected"
    debug_dir = output_root / "debug" / request_id
    corrected_dir.mkdir(parents=True, exist_ok=True)
    debug_dir.mkdir(parents=True, exist_ok=True)

    safe_stem = _safe_stem(original_filename)
    corrected_name = f"{request_id}_{safe_stem}__ocr_input.png"
    corrected_path = corrected_dir / corrected_name
    final_image = deskew_result["final_image"]
    save_image(corrected_path, final_image)

    artifacts: dict[str, str] = {"corrected_image": corrected_path.as_posix()}

    status = deskew_result["status"]
    before_image = deskew_result["before_image"]
    save_image(debug_dir / "00_before_deskew.png", before_image)

    before_hough = deskew_result.get("before_hough")
    if before_hough is not None:
        save_image(debug_dir / "01_edges_before.png", cv2.cvtColor(before_hough["edges_image"], cv2.COLOR_GRAY2BGR))
        before_banner = [
            f"status={status}",
            f"estimated_angle={_fmt_angle(deskew_result['estimated_angle'])}",
            f"accepted_lines={deskew_result['accepted_line_count']}/{deskew_result['candidate_count']}",
        ]
        save_image(debug_dir / "02_hough_before.png", _draw_hough_overlay(before_image, before_hough, before_banner))
    else:
        save_image(debug_dir / "01_edges_before.png", before_image)
        placeholder = before_image.copy()
        _put_banner(placeholder, [f"status={status}", "no Hough data (deskew failed before estimation)"])
        save_image(debug_dir / "02_hough_before.png", placeholder)

    candidate_image = deskew_result.get("candidate_image")
    if candidate_image is not None:
        save_image(debug_dir / "03_rotated_candidate.png", candidate_image)
        after_hough = deskew_result.get("after_hough")
        if after_hough is not None:
            save_image(debug_dir / "04_edges_after.png", cv2.cvtColor(after_hough["edges_image"], cv2.COLOR_GRAY2BGR))
            after_banner = [
                f"status={status}",
                f"applied_rotation={_fmt_angle(deskew_result['applied_rotation'])}",
                f"residual_angle={_fmt_angle(deskew_result['residual_angle'])}",
                f"accepted_lines_after={after_hough['accepted_count']}",
            ]
            save_image(debug_dir / "05_hough_after.png", _draw_hough_overlay(candidate_image, after_hough, after_banner))
        else:
            save_image(debug_dir / "04_edges_after.png", candidate_image)
            save_image(debug_dir / "05_hough_after.png", candidate_image)
    else:
        placeholder = before_image.copy()
        _put_banner(placeholder, [f"no rotation candidate generated (status={status})"])
        save_image(debug_dir / "03_rotated_candidate.png", placeholder)
        save_image(debug_dir / "04_edges_after.png", placeholder)
        save_image(debug_dir / "05_hough_after.png", placeholder)

    save_image(debug_dir / "06_final_ocr_input.png", final_image)
    save_image(debug_dir / "07_before_after.png", _side_by_side(before_image, final_image, status))

    if deskew_result.get("fallback_attempted"):
        deskewed_candidate = candidate_image if candidate_image is not None else before_image
        save_image(debug_dir / "08_deskewed_ocr_candidate.png", deskewed_candidate)
        save_image(debug_dir / "09_pre_deskew_fallback.png", before_image)
        save_image(debug_dir / "10_selected_ocr_input.png", final_image)

    metadata = build_deskew_metadata(
        request_id=request_id,
        original_filename=original_filename,
        deskew_result=deskew_result,
        corrected_artifact=artifacts["corrected_image"],
    )
    metadata_path = debug_dir / "deskew_metadata.json"
    metadata_path.write_text(json.dumps(metadata, ensure_ascii=False, indent=2), encoding="utf-8")
    artifacts["metadata"] = metadata_path.as_posix()
    artifacts["debug_dir"] = debug_dir.as_posix()

    uncertain_or_rejected = status in {
        "insufficient_evidence",
        "angle_out_of_range",
        "rejected_no_improvement",
        "failed_fallback_to_original",
        "ocr_fallback_to_pre_deskew",
    }
    if uncertain_or_rejected:
        review_dir = output_root / "review"
        review_dir.mkdir(parents=True, exist_ok=True)
        review_path = review_dir / corrected_name
        save_image(review_path, final_image)
        artifacts["review_image"] = review_path.as_posix()

    return artifacts
