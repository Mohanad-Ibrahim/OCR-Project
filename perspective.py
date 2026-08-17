from __future__ import annotations

import importlib.util
import json
import re
import threading
from pathlib import Path
from typing import Any

import cv2
import numpy as np

from io_utils.image_io import save_image
from preprocessing import order_points, resize_to_max_side


WHITE_BORDER = (255, 255, 255)

# Geometric acceptance thresholds for requirement 4's validation checklist.
# Table quadrilaterals (built from detected grid lines, not a page silhouette)
# are allowed a lower coverage floor since a table legitimately occupies less
# of the frame than the full page.
MIN_PAGE_COVERAGE_RATIO = 0.35
MIN_TABLE_COVERAGE_RATIO = 0.20
MIN_ASPECT_RATIO = 0.35
MAX_ASPECT_RATIO = 2.8
MAX_SIDE_STRETCH_RATIO = 1.6
MIN_EDGE_SUPPORT_RATIO = 0.55
MIN_CONTENT_COVERAGE_RATIO = 0.90

PREVIEW_MAX_SIDE = 1600


# ---------------------------------------------------------------------------
# Shared geometry evidence
# ---------------------------------------------------------------------------


def _content_mask(image: np.ndarray) -> np.ndarray:
    """Rough ink/content density mask, used only to check that a candidate
    quadrilateral would not crop real page content (table lines, text)."""
    gray = cv2.cvtColor(image, cv2.COLOR_BGR2GRAY) if image.ndim == 3 else image
    blurred = cv2.GaussianBlur(gray, (5, 5), 0)
    mask = cv2.adaptiveThreshold(blurred, 255, cv2.ADAPTIVE_THRESH_GAUSSIAN_C, cv2.THRESH_BINARY_INV, 25, 10)
    kernel = cv2.getStructuringElement(cv2.MORPH_RECT, (9, 9))
    return cv2.dilate(mask, kernel, iterations=1)


def _content_coverage_ratio(points: np.ndarray, content_mask: np.ndarray) -> float:
    total = float(cv2.countNonZero(content_mask))
    if total <= 0:
        return 1.0
    quad_mask = np.zeros_like(content_mask)
    cv2.fillConvexPoly(quad_mask, points.astype(np.int32), 255)
    # content_mask was built with its own dilation (to connect nearby ink
    # into blobs), which pushes boundary-hugging ink a few pixels past a
    # tightly-fit quad edge. Grow the quad mask by the same margin so a quad
    # that correctly traces the true boundary isn't penalized for that.
    quad_mask = cv2.dilate(quad_mask, np.ones((9, 9), np.uint8), iterations=1)
    inside = float(cv2.countNonZero(cv2.bitwise_and(content_mask, quad_mask)))
    return inside / total


def _edge_support_ratio(points: np.ndarray, edges: np.ndarray, *, sample_step: float = 6.0, tolerance: int = 6) -> float:
    """Fraction of points sampled along the quad's 4 edges that land near a
    real Canny edge pixel -- guards against a geometrically plausible quad
    that is not actually backed by a real boundary in the image."""
    ordered = order_points(points)
    height, width = edges.shape[:2]
    dilated = cv2.dilate(edges, np.ones((tolerance, tolerance), np.uint8))
    total = 0
    supported = 0
    for start, end in zip(ordered, np.roll(ordered, -1, axis=0)):
        length = float(np.linalg.norm(end - start))
        steps = max(2, int(length // sample_step))
        for t in np.linspace(0.0, 1.0, steps):
            x, y = start + (end - start) * t
            xi, yi = int(round(x)), int(round(y))
            if 0 <= xi < width and 0 <= yi < height:
                total += 1
                if dilated[yi, xi] > 0:
                    supported += 1
    return (supported / total) if total else 0.0


def validate_quadrilateral(
    points: np.ndarray,
    image: np.ndarray,
    *,
    edges: np.ndarray,
    content_mask: np.ndarray,
    min_coverage_ratio: float,
) -> dict[str, Any]:
    """Requirement 4: convex, sufficient coverage, real line/contour support,
    plausible aspect ratio, no extreme stretching, no visible clipping."""
    height, width = image.shape[:2]
    image_area = float(height * width)
    reasons: list[str] = []

    convex = bool(cv2.isContourConvex(points.astype(np.int32)))
    if not convex:
        reasons.append("not_convex")

    area = float(cv2.contourArea(points.astype(np.float32)))
    coverage_ratio = (area / image_area) if image_area else 0.0
    if coverage_ratio < min_coverage_ratio:
        reasons.append("insufficient_coverage")

    ordered = order_points(points)
    top_left, top_right, bottom_right, bottom_left = ordered
    width_a = float(np.linalg.norm(bottom_right - bottom_left))
    width_b = float(np.linalg.norm(top_right - top_left))
    height_a = float(np.linalg.norm(top_right - bottom_right))
    height_b = float(np.linalg.norm(top_left - bottom_left))
    max_width = max(width_a, width_b)
    max_height = max(height_a, height_b)
    aspect_ratio = (max_width / max_height) if max_height else 0.0
    if not (MIN_ASPECT_RATIO <= aspect_ratio <= MAX_ASPECT_RATIO):
        reasons.append("implausible_aspect_ratio")

    width_stretch = max(width_a, width_b) / max(1.0, min(width_a, width_b))
    height_stretch = max(height_a, height_b) / max(1.0, min(height_a, height_b))
    stretch_ratio = max(width_stretch, height_stretch)
    if stretch_ratio > MAX_SIDE_STRETCH_RATIO:
        reasons.append("extreme_stretching")

    edge_support_ratio = _edge_support_ratio(points, edges)
    if edge_support_ratio < MIN_EDGE_SUPPORT_RATIO:
        reasons.append("insufficient_line_support")

    content_coverage_ratio = _content_coverage_ratio(points, content_mask)
    if content_coverage_ratio < MIN_CONTENT_COVERAGE_RATIO:
        reasons.append("visible_content_clipping")

    return {
        "accepted": not reasons,
        "reasons": reasons,
        "metrics": {
            "convex": convex,
            "coverage_ratio": round(coverage_ratio, 4),
            "aspect_ratio": round(aspect_ratio, 4),
            "stretch_ratio": round(stretch_ratio, 4),
            "edge_support_ratio": round(edge_support_ratio, 4),
            "content_coverage_ratio": round(content_coverage_ratio, 4),
        },
    }


# ---------------------------------------------------------------------------
# Candidate quadrilateral finders
# ---------------------------------------------------------------------------


def find_page_quadrilateral(image: np.ndarray, *, edges: np.ndarray, content_mask: np.ndarray) -> dict[str, Any]:
    """Requirement 2: a reliable four-corner page quadrilateral."""
    height, width = image.shape[:2]
    image_area = height * width
    gray = cv2.cvtColor(image, cv2.COLOR_BGR2GRAY) if image.ndim == 3 else image
    blurred = cv2.GaussianBlur(gray, (5, 5), 0)
    local_edges = cv2.Canny(blurred, 75, 200)
    kernel = cv2.getStructuringElement(cv2.MORPH_RECT, (5, 5))
    closed = cv2.morphologyEx(local_edges, cv2.MORPH_CLOSE, kernel, iterations=2)
    contours, _ = cv2.findContours(closed, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    contours = sorted(contours, key=cv2.contourArea, reverse=True)[:8]

    best_points = None
    best_validation = None
    considered = 0
    for contour in contours:
        area = cv2.contourArea(contour)
        if area < image_area * 0.05 or area > image_area * 0.995:
            continue
        perimeter = cv2.arcLength(contour, True)
        approx = cv2.approxPolyDP(contour, 0.02 * perimeter, True)
        if len(approx) != 4:
            continue
        considered += 1
        points = approx.reshape(4, 2).astype(np.float32)
        validation = validate_quadrilateral(
            points, image, edges=edges, content_mask=content_mask, min_coverage_ratio=MIN_PAGE_COVERAGE_RATIO
        )
        if best_validation is None or (not best_validation["accepted"] and validation["accepted"]):
            best_points, best_validation = points, validation
        if validation["accepted"]:
            break

    return {"kind": "page_quadrilateral", "points": best_points, "validation": best_validation, "candidates_considered": considered}


def find_table_quadrilateral(image: np.ndarray, *, edges: np.ndarray, content_mask: np.ndarray) -> dict[str, Any]:
    """Requirement 3: fallback outer-table quadrilateral built from detected
    horizontal/vertical grid lines when page edges are absent."""
    height, width = image.shape[:2]
    image_area = height * width
    gray = cv2.cvtColor(image, cv2.COLOR_BGR2GRAY) if image.ndim == 3 else image
    binary = cv2.adaptiveThreshold(gray, 255, cv2.ADAPTIVE_THRESH_GAUSSIAN_C, cv2.THRESH_BINARY_INV, 25, 10)

    horizontal_kernel = cv2.getStructuringElement(cv2.MORPH_RECT, (max(20, width // 25), 1))
    vertical_kernel = cv2.getStructuringElement(cv2.MORPH_RECT, (1, max(20, height // 25)))
    horizontal_lines = cv2.morphologyEx(binary, cv2.MORPH_OPEN, horizontal_kernel, iterations=1)
    vertical_lines = cv2.morphologyEx(binary, cv2.MORPH_OPEN, vertical_kernel, iterations=1)
    grid_mask = cv2.bitwise_or(horizontal_lines, vertical_lines)
    # Only enough dilation to bridge small gaps between horizontal/vertical
    # line fragments into one contour -- excess dilation pushes the outer
    # boundary past the real grid lines, past what Canny edges can support.
    grid_mask = cv2.dilate(grid_mask, cv2.getStructuringElement(cv2.MORPH_RECT, (3, 3)), iterations=1)

    contours, _ = cv2.findContours(grid_mask, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    if not contours:
        return {"kind": "table_quadrilateral", "points": None, "validation": None, "candidates_considered": 0}

    largest = max(contours, key=cv2.contourArea)
    area = cv2.contourArea(largest)
    if area < image_area * 0.05:
        return {"kind": "table_quadrilateral", "points": None, "validation": None, "candidates_considered": 0}

    points = cv2.boxPoints(cv2.minAreaRect(largest)).astype(np.float32)
    validation = validate_quadrilateral(
        points, image, edges=edges, content_mask=content_mask, min_coverage_ratio=MIN_TABLE_COVERAGE_RATIO
    )
    return {"kind": "table_quadrilateral", "points": points, "validation": validation, "candidates_considered": 1}


def warp_to_quadrilateral(image: np.ndarray, points: np.ndarray) -> tuple[np.ndarray, np.ndarray, tuple[int, int]]:
    """Requirement 5: cv2.getPerspectiveTransform + cv2.warpPerspective."""
    ordered = order_points(points)
    top_left, top_right, bottom_right, bottom_left = ordered
    width_a = np.linalg.norm(bottom_right - bottom_left)
    width_b = np.linalg.norm(top_right - top_left)
    max_width = max(1, int(max(width_a, width_b)))
    height_a = np.linalg.norm(top_right - bottom_right)
    height_b = np.linalg.norm(top_left - bottom_left)
    max_height = max(1, int(max(height_a, height_b)))

    destination = np.array(
        [[0, 0], [max_width - 1, 0], [max_width - 1, max_height - 1], [0, max_height - 1]],
        dtype=np.float32,
    )
    matrix = cv2.getPerspectiveTransform(ordered, destination)
    warped = cv2.warpPerspective(
        image, matrix, (max_width, max_height), flags=cv2.INTER_LINEAR, borderMode=cv2.BORDER_CONSTANT, borderValue=WHITE_BORDER
    )
    return warped, matrix, (max_width, max_height)


# ---------------------------------------------------------------------------
# UVDoc fallback (requirements 6-8): feature-flagged, initialized once.
# ---------------------------------------------------------------------------


class UVDocModelProvider:
    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._model: Any = None
        self._supported: bool | None = None

    def supported(self) -> bool:
        if self._supported is None:
            self._supported = importlib.util.find_spec("paddlex") is not None
        return self._supported

    def get(self, device: str) -> Any:
        if self._model is not None:
            return self._model
        with self._lock:
            if self._model is None:
                import paddlex  # local import: only touched when UVDoc fallback is actually reached

                self._model = paddlex.create_model(model_name="UVDoc", device=device)
            return self._model

    def status(self) -> dict[str, Any]:
        return {"supported": self.supported(), "initialized": self._model is not None}

    def clear_for_tests(self) -> None:
        with self._lock:
            self._model = None


UVDOC_PROVIDER = UVDocModelProvider()


def uvdoc_supported() -> bool:
    return UVDOC_PROVIDER.supported()


def apply_uvdoc_correction(image: np.ndarray, *, device: str) -> np.ndarray | None:
    try:
        model = UVDOC_PROVIDER.get(device)
        outputs = list(model.predict(input=image))
        if not outputs:
            return None
        rectified = outputs[0].get("doctr_img")
        if rectified is None:
            return None
        rectified = np.array(rectified)
        if rectified.size == 0:
            return None
        if rectified.ndim == 3 and rectified.shape[2] == 3:
            rectified = cv2.cvtColor(rectified, cv2.COLOR_RGB2BGR)
        return rectified
    except Exception:
        # UVDoc must never break OCR; treat any failure as "no candidate."
        return None


# ---------------------------------------------------------------------------
# Orchestrator
# ---------------------------------------------------------------------------


def _serialize_attempt(attempt: dict[str, Any] | None) -> dict[str, Any] | None:
    if attempt is None:
        return None
    points = attempt.get("points")
    return {
        "kind": attempt.get("kind"),
        "points": points.tolist() if points is not None else None,
        "validation": attempt.get("validation"),
        "candidates_considered": attempt.get("candidates_considered"),
    }


def run_perspective_correction(image: np.ndarray, *, settings: Any) -> dict[str, Any]:
    """Requirement 1-8: generate a geometrically-validated perspective
    correction candidate (page quad -> table quad -> UVDoc fallback), or
    report that no reliable evidence was found. Never raises; the original
    image is always preserved as ``before_image``/fallback ``final_image``.

    OCR-based "candidate safety" (requirement re: retry/keep-or-reject based
    on structural quality) happens in the caller (pipeline.py), which is the
    only place that already knows how to run OCR + header detection + build
    rows -- this function only ever decides GEOMETRIC plausibility.
    """
    height, width = image.shape[:2]
    result: dict[str, Any] = {
        "status": "no_reliable_evidence",
        "method": None,
        "rejection_reason": None,
        "before_image": image,
        "candidate_image": None,
        "final_image": image,
        "input_width": width,
        "input_height": height,
        "candidate_width": None,
        "candidate_height": None,
        "quad_points": None,
        "geometric_validation": None,
        "page_quad_attempt": None,
        "table_quad_attempt": None,
        "uvdoc_attempted": False,
        "uvdoc_available": False,
        # Populated later by pipeline.py once/if the OCR-based safety check runs.
        "candidate_ocr_attempted": False,
        "candidate_accepted": False,
        "candidate_rejection_reason": None,
        "selected_source": "original",
        "original_structural_score": None,
        "candidate_structural_score": None,
    }

    try:
        gray = cv2.cvtColor(image, cv2.COLOR_BGR2GRAY) if image.ndim == 3 else image
        edges = cv2.Canny(cv2.GaussianBlur(gray, (5, 5), 0), 75, 200)
        content_mask = _content_mask(image)

        def _accept(attempt: dict[str, Any], method: str) -> dict[str, Any]:
            candidate, _matrix, _size = warp_to_quadrilateral(image, attempt["points"])
            candidate = resize_to_max_side(candidate)
            ch, cw = candidate.shape[:2]
            result.update(
                {
                    "status": "candidate_generated",
                    "method": method,
                    "candidate_image": candidate,
                    "candidate_width": cw,
                    "candidate_height": ch,
                    "quad_points": attempt["points"].tolist(),
                    "geometric_validation": attempt["validation"],
                }
            )
            return result

        page_attempt = find_page_quadrilateral(image, edges=edges, content_mask=content_mask)
        result["page_quad_attempt"] = _serialize_attempt(page_attempt)
        if page_attempt["validation"] is not None and page_attempt["validation"]["accepted"]:
            return _accept(page_attempt, "page_quadrilateral")

        table_attempt = find_table_quadrilateral(image, edges=edges, content_mask=content_mask)
        result["table_quad_attempt"] = _serialize_attempt(table_attempt)
        if table_attempt["validation"] is not None and table_attempt["validation"]["accepted"]:
            return _accept(table_attempt, "table_quadrilateral")

        result["rejection_reason"] = "no_reliable_quadrilateral_evidence"

        if getattr(settings, "perspective_use_uvdoc", False):
            result["uvdoc_available"] = uvdoc_supported()
            if result["uvdoc_available"]:
                result["uvdoc_attempted"] = True
                rectified = apply_uvdoc_correction(image, device=getattr(settings, "device", "cpu"))
                if rectified is not None:
                    candidate = resize_to_max_side(rectified)
                    ch, cw = candidate.shape[:2]
                    result.update(
                        {
                            "status": "candidate_generated",
                            "method": "uvdoc",
                            "candidate_image": candidate,
                            "candidate_width": cw,
                            "candidate_height": ch,
                        }
                    )
                    return result
                result["rejection_reason"] = "uvdoc_failed_or_empty_output"
            else:
                result["rejection_reason"] = "no_reliable_quadrilateral_evidence_and_uvdoc_unsupported"

        return result

    except Exception as exc:  # perspective correction must never break OCR
        result["status"] = "failed_fallback_to_original"
        result["rejection_reason"] = f"{type(exc).__name__}: {exc}"
        result["candidate_image"] = None
        return result


# ---------------------------------------------------------------------------
# Artifacts (requirement: save only a lean, explicitly-listed set)
# ---------------------------------------------------------------------------


def _safe_stem(name: str) -> str:
    stem = Path(name or "upload").stem
    stem = re.sub(r"[^A-Za-z0-9._-]+", "_", stem).strip("._")
    return (stem or "upload")[:80]


def _resize_to_max_side_generic(image: np.ndarray, max_side: int) -> np.ndarray:
    height, width = image.shape[:2]
    largest = max(height, width)
    if largest <= max_side:
        return image
    scale = max_side / float(largest)
    target_w = max(1, int(round(width * scale)))
    target_h = max(1, int(round(height * scale)))
    return cv2.resize(image, (target_w, target_h), interpolation=cv2.INTER_AREA)


def _put_banner(image: np.ndarray, lines: list[str]) -> None:
    y = 22
    for text in lines:
        (tw, th), baseline = cv2.getTextSize(text, cv2.FONT_HERSHEY_SIMPLEX, 0.5, 1)
        cv2.rectangle(image, (4, y - th - 5), (4 + tw + 5, y + baseline + 1), (255, 255, 255), -1)
        cv2.putText(image, text, (6, y), cv2.FONT_HERSHEY_SIMPLEX, 0.5, (0, 0, 0), 1, cv2.LINE_AA)
        y += th + 10


def _before_after_preview(before_image: np.ndarray, after_image: np.ndarray, perspective_result: dict[str, Any]) -> np.ndarray:
    before_small = _resize_to_max_side_generic(before_image, PREVIEW_MAX_SIDE // 2)
    after_small = _resize_to_max_side_generic(after_image, PREVIEW_MAX_SIDE // 2)
    height = max(before_small.shape[0], after_small.shape[0])

    def pad(img: np.ndarray) -> np.ndarray:
        canvas = np.full((height, img.shape[1], 3), 255, dtype=np.uint8)
        canvas[: img.shape[0], : img.shape[1]] = img
        return canvas

    combined = np.hstack([pad(before_small), np.full((height, 4, 3), 0, dtype=np.uint8), pad(after_small)])
    combined = _resize_to_max_side_generic(combined, PREVIEW_MAX_SIDE)
    _put_banner(
        combined,
        [
            f"before (left) | after (right)  status={perspective_result.get('status')}",
            f"method={perspective_result.get('method')}  selected={perspective_result.get('selected_source')}",
        ],
    )
    return combined


def build_perspective_metadata(
    *,
    request_id: str,
    original_filename: str,
    perspective_result: dict[str, Any],
    artifacts: dict[str, str],
) -> dict[str, Any]:
    return {
        "request_id": request_id,
        "original_filename": original_filename,
        "input_width": perspective_result["input_width"],
        "input_height": perspective_result["input_height"],
        "status": perspective_result["status"],
        "method": perspective_result["method"],
        "rejection_reason": perspective_result["rejection_reason"],
        "page_quad_attempt": perspective_result.get("page_quad_attempt"),
        "table_quad_attempt": perspective_result.get("table_quad_attempt"),
        "uvdoc_attempted": perspective_result.get("uvdoc_attempted"),
        "uvdoc_available": perspective_result.get("uvdoc_available"),
        "quad_points": perspective_result.get("quad_points"),
        "geometric_validation": perspective_result.get("geometric_validation"),
        "candidate_width": perspective_result.get("candidate_width"),
        "candidate_height": perspective_result.get("candidate_height"),
        "candidate_ocr_attempted": perspective_result.get("candidate_ocr_attempted"),
        "candidate_accepted": perspective_result.get("candidate_accepted"),
        "candidate_rejection_reason": perspective_result.get("candidate_rejection_reason"),
        "selected_source": perspective_result.get("selected_source"),
        "original_structural_score": perspective_result.get("original_structural_score"),
        "candidate_structural_score": perspective_result.get("candidate_structural_score"),
        "artifacts": {key: value for key, value in artifacts.items() if key != "debug_dir"},
    }


def save_perspective_artifacts(
    *,
    request_id: str,
    original_filename: str,
    perspective_result: dict[str, Any],
    output_root: Path,
) -> dict[str, str]:
    """Persist only: pre-perspective image, perspective candidate, selected
    OCR input, one capped before/after JPEG preview, and metadata.json.

    A failure here must never propagate as an OCR failure; callers wrap this
    in try/except.
    """
    output_root = Path(output_root)
    debug_dir = output_root / "debug" / request_id
    debug_dir.mkdir(parents=True, exist_ok=True)
    _safe_stem(original_filename)  # validated for future use / consistency with fine_deskew naming

    artifacts: dict[str, str] = {}

    before_image = perspective_result["before_image"]
    before_path = debug_dir / "00_pre_perspective.png"
    save_image(before_path, before_image)
    artifacts["pre_perspective_image"] = before_path.as_posix()

    candidate_image = perspective_result.get("candidate_image")
    if candidate_image is not None:
        candidate_path = debug_dir / "01_perspective_candidate.png"
        save_image(candidate_path, candidate_image)
        artifacts["perspective_candidate_image"] = candidate_path.as_posix()

    final_image = perspective_result.get("final_image", before_image)
    selected_path = debug_dir / "02_selected_ocr_input.png"
    save_image(selected_path, final_image)
    artifacts["selected_ocr_input"] = selected_path.as_posix()

    preview = _before_after_preview(before_image, candidate_image if candidate_image is not None else before_image, perspective_result)
    preview_path = debug_dir / "03_before_after_preview.jpg"
    save_image(preview_path, preview)
    artifacts["before_after_preview"] = preview_path.as_posix()

    metadata = build_perspective_metadata(
        request_id=request_id,
        original_filename=original_filename,
        perspective_result=perspective_result,
        artifacts=artifacts,
    )
    metadata_path = debug_dir / "perspective_metadata.json"
    metadata_path.write_text(json.dumps(metadata, ensure_ascii=False, indent=2), encoding="utf-8")
    artifacts["metadata"] = metadata_path.as_posix()
    artifacts["debug_dir"] = debug_dir.as_posix()
    return artifacts
