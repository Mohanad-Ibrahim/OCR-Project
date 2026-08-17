from __future__ import annotations

from pathlib import Path

import cv2
import numpy as np
import pytest

import perspective as persp
from config.settings import AppSettings
from io_utils.image_io import save_image
from pipeline import run_pipeline


# ---------------------------------------------------------------------------
# Synthetic image builders
# ---------------------------------------------------------------------------


def _bordered_page_image(width: int = 800, height: int = 1000, *, margin: int = 40, thickness: int = 6) -> np.ndarray:
    """A clean white canvas with a solid black rectangular border (page edge)
    and a few filled rows inside it (simulated table content), so both the
    page-quad contour AND the content-coverage check have real evidence."""
    image = np.full((height, width, 3), 255, dtype=np.uint8)
    cv2.rectangle(image, (margin, margin), (width - margin, height - margin), (0, 0, 0), thickness)
    for row in range(6):
        y = margin + 60 + row * 120
        cv2.rectangle(image, (margin + 30, y), (width - margin - 30, y + 20), (0, 0, 0), -1)
    return image


def _blank_image(width: int = 800, height: int = 1000) -> np.ndarray:
    return np.full((height, width, 3), 255, dtype=np.uint8)


def _gridded_table_image(width: int = 900, height: int = 700, *, margin: int = 60) -> np.ndarray:
    """No page border, but a dense horizontal/vertical grid -- exercises the
    table-quadrilateral fallback."""
    image = np.full((height, width, 3), 255, dtype=np.uint8)
    rows, cols = 7, 4
    for r in range(rows + 1):
        y = margin + r * ((height - 2 * margin) // rows)
        cv2.line(image, (margin, y), (width - margin, y), (0, 0, 0), 3)
    for c in range(cols + 1):
        x = margin + c * ((width - 2 * margin) // cols)
        cv2.line(image, (x, margin), (x, height - margin), (0, 0, 0), 3)
    return image


# ---------------------------------------------------------------------------
# Geometry / validation unit tests
# ---------------------------------------------------------------------------


def test_bordered_page_produces_accepted_quadrilateral():
    image = _bordered_page_image()
    gray = cv2.cvtColor(image, cv2.COLOR_BGR2GRAY)
    edges = cv2.Canny(cv2.GaussianBlur(gray, (5, 5), 0), 75, 200)
    content_mask = persp._content_mask(image)

    attempt = persp.find_page_quadrilateral(image, edges=edges, content_mask=content_mask)

    assert attempt["points"] is not None
    assert attempt["validation"]["accepted"] is True, attempt["validation"]["reasons"]
    assert attempt["validation"]["metrics"]["convex"] is True


def test_blank_image_has_no_reliable_page_quadrilateral():
    image = _blank_image()
    gray = cv2.cvtColor(image, cv2.COLOR_BGR2GRAY)
    edges = cv2.Canny(cv2.GaussianBlur(gray, (5, 5), 0), 75, 200)
    content_mask = persp._content_mask(image)

    attempt = persp.find_page_quadrilateral(image, edges=edges, content_mask=content_mask)

    assert attempt["points"] is None or attempt["validation"]["accepted"] is False


def test_grid_image_produces_accepted_table_quadrilateral():
    image = _gridded_table_image()
    gray = cv2.cvtColor(image, cv2.COLOR_BGR2GRAY)
    edges = cv2.Canny(cv2.GaussianBlur(gray, (5, 5), 0), 75, 200)
    content_mask = persp._content_mask(image)

    attempt = persp.find_table_quadrilateral(image, edges=edges, content_mask=content_mask)

    assert attempt["points"] is not None
    assert attempt["validation"]["accepted"] is True, attempt["validation"]["reasons"]


def test_degenerate_sliver_quadrilateral_is_rejected_for_stretching():
    # A near-zero-height quad: extreme stretching / implausible aspect ratio.
    image = _bordered_page_image()
    sliver = np.array([[50, 50], [750, 50], [750, 56], [50, 56]], dtype=np.float32)
    gray = cv2.cvtColor(image, cv2.COLOR_BGR2GRAY)
    edges = cv2.Canny(cv2.GaussianBlur(gray, (5, 5), 0), 75, 200)
    content_mask = persp._content_mask(image)

    validation = persp.validate_quadrilateral(
        sliver, image, edges=edges, content_mask=content_mask, min_coverage_ratio=persp.MIN_PAGE_COVERAGE_RATIO
    )

    assert validation["accepted"] is False
    assert "implausible_aspect_ratio" in validation["reasons"] or "insufficient_coverage" in validation["reasons"]


def test_offscreen_quadrilateral_has_no_line_support():
    # Plausible shape/coverage/aspect ratio, but not backed by any real edges.
    image = _blank_image()
    quad = np.array([[100, 100], [700, 100], [700, 900], [100, 900]], dtype=np.float32)
    gray = cv2.cvtColor(image, cv2.COLOR_BGR2GRAY)
    edges = cv2.Canny(cv2.GaussianBlur(gray, (5, 5), 0), 75, 200)
    content_mask = persp._content_mask(image)

    validation = persp.validate_quadrilateral(
        quad, image, edges=edges, content_mask=content_mask, min_coverage_ratio=persp.MIN_PAGE_COVERAGE_RATIO
    )

    assert validation["accepted"] is False
    assert "insufficient_line_support" in validation["reasons"]


def test_warp_to_quadrilateral_produces_expected_dimensions():
    image = _bordered_page_image()
    quad = np.array([[40, 40], [760, 40], [760, 960], [40, 960]], dtype=np.float32)

    warped, matrix, (out_w, out_h) = persp.warp_to_quadrilateral(image, quad)

    assert warped.shape[1] == out_w
    assert warped.shape[0] == out_h
    assert out_w == pytest.approx(720, abs=2)
    assert out_h == pytest.approx(920, abs=2)
    assert matrix.shape == (3, 3)


def test_run_perspective_correction_never_mutates_input():
    image = _bordered_page_image()
    original = image.copy()
    settings = AppSettings(perspective_enabled=True, perspective_use_uvdoc=False)

    persp.run_perspective_correction(image, settings=settings)

    assert np.array_equal(image, original)


def test_run_perspective_correction_generates_candidate_for_bordered_page():
    image = _bordered_page_image()
    settings = AppSettings(perspective_enabled=True, perspective_use_uvdoc=False)

    result = persp.run_perspective_correction(image, settings=settings)

    assert result["status"] == "candidate_generated"
    assert result["method"] == "page_quadrilateral"
    assert result["candidate_image"] is not None
    assert result["candidate_width"] is not None and result["candidate_height"] is not None


def test_run_perspective_correction_reports_no_evidence_for_blank_image():
    image = _blank_image()
    settings = AppSettings(perspective_enabled=True, perspective_use_uvdoc=False)

    result = persp.run_perspective_correction(image, settings=settings)

    assert result["status"] == "no_reliable_evidence"
    assert result["candidate_image"] is None
    assert result["rejection_reason"] is not None


def test_run_perspective_correction_does_not_attempt_uvdoc_when_flag_disabled():
    image = _blank_image()
    settings = AppSettings(perspective_enabled=True, perspective_use_uvdoc=False)

    result = persp.run_perspective_correction(image, settings=settings)

    assert result["uvdoc_attempted"] is False


# ---------------------------------------------------------------------------
# Pipeline integration (candidate safety) -- fully mocked OCR, no GPU needed
# ---------------------------------------------------------------------------


class FakeOCREngine:
    """Fakes PaddleOCR's predict() API. token_plan(image_path) returns the
    rec_texts/rec_scores/rec_boxes triple to serve for that specific call."""

    def __init__(self, token_plan):
        self.token_plan = token_plan
        self.calls: list[str] = []

    def predict(self, image_path):
        self.calls.append(image_path)
        texts, scores, boxes = self.token_plan(image_path)
        return [{"res": {"rec_texts": texts, "rec_scores": scores, "rec_boxes": boxes}}]


HEADER_ROW = (
    ["Test", "Result", "Reference Range", "Unit"],
    [0.95, 0.95, 0.95, 0.95],
    [[10, 10, 90, 40], [150, 10, 250, 40], [300, 10, 450, 40], [500, 10, 560, 40]],
)
DATA_ROW = (
    ["Hemoglobin", "13.5", "13.0 - 17.0", "g/dL"],
    [0.95, 0.95, 0.95, 0.95],
    [[10, 60, 90, 90], [150, 60, 250, 90], [300, 60, 450, 90], [500, 60, 560, 90]],
)
NO_HEADER_ROW = (
    ["random", "garbled", "text"],
    [0.4, 0.4, 0.4],
    [[10, 10, 90, 40], [150, 10, 250, 40], [300, 10, 450, 40]],
)


def _concat(*rows):
    texts, scores, boxes = [], [], []
    for row_texts, row_scores, row_boxes in rows:
        texts.extend(row_texts)
        scores.extend(row_scores)
        boxes.extend(row_boxes)
    return texts, scores, boxes


def _build_settings(tmp_path, image_path, **overrides):
    kwargs = dict(
        image_path=str(image_path),
        output_dir=str(tmp_path / "output"),
        device="cpu",
        perspective_enabled=True,
        perspective_use_uvdoc=False,
    )
    kwargs.update(overrides)
    return AppSettings(**kwargs)


def _page_image_path(tmp_path) -> Path:
    path = tmp_path / "bordered_page.png"
    save_image(path, _bordered_page_image())
    return path


def test_perspective_disabled_by_default_skips_correction_entirely(tmp_path):
    image_path = tmp_path / "input.png"
    save_image(image_path, _bordered_page_image())
    settings = AppSettings(image_path=str(image_path), output_dir=str(tmp_path / "output"), device="cpu")
    fake = FakeOCREngine(lambda p: _concat(HEADER_ROW, DATA_ROW))

    result = run_pipeline(settings, ocr=fake)

    assert len(fake.calls) == 1
    assert result["document_processing"]["perspective_correction"]["enabled"] is False


def test_no_reliable_evidence_never_forces_extra_ocr_calls(tmp_path):
    image_path = tmp_path / "blank.png"
    save_image(image_path, _blank_image())
    settings = _build_settings(tmp_path, image_path)
    fake = FakeOCREngine(lambda p: _concat(HEADER_ROW, DATA_ROW))

    result = run_pipeline(settings, ocr=fake)

    assert len(fake.calls) == 1
    info = result["document_processing"]["perspective_correction"]
    assert info["status"] == "no_reliable_evidence"
    assert info["candidate_ocr_attempted"] is False


def test_candidate_accepted_when_structurally_better(tmp_path):
    settings = _build_settings(tmp_path, _page_image_path(tmp_path))

    def plan(path):
        if "perspective_candidate" in path:
            return _concat(HEADER_ROW, DATA_ROW)
        return NO_HEADER_ROW

    fake = FakeOCREngine(plan)
    debug_sink: dict = {}
    result = run_pipeline(settings, ocr=fake, debug_sink=debug_sink)

    info = result["document_processing"]["perspective_correction"]
    assert info["candidate_ocr_attempted"] is True
    assert info["candidate_accepted"] is True
    assert info["selected_source"] == "page_quadrilateral"
    assert "perspective_candidate" in debug_sink["ocr_input_path"] or "fine_deskewed" in debug_sink["ocr_input_path"]


def test_candidate_rejected_when_it_loses_a_reliable_header(tmp_path):
    settings = _build_settings(tmp_path, _page_image_path(tmp_path))

    def plan(path):
        if "perspective_candidate" in path:
            return NO_HEADER_ROW
        return _concat(HEADER_ROW, DATA_ROW)

    fake = FakeOCREngine(plan)
    result = run_pipeline(settings, ocr=fake)

    info = result["document_processing"]["perspective_correction"]
    assert info["candidate_accepted"] is False
    assert info["candidate_rejection_reason"] == "perspective_lost_reliable_header"
    assert info["selected_source"] == "original"


def test_candidate_rejected_when_structurally_worse_without_losing_header(tmp_path):
    settings = _build_settings(tmp_path, _page_image_path(tmp_path))

    def plan(path):
        if "perspective_candidate" in path:
            # Header still found, but far fewer resolved rows/fields than the original.
            return HEADER_ROW
        return _concat(HEADER_ROW, DATA_ROW, DATA_ROW, DATA_ROW)

    fake = FakeOCREngine(plan)
    result = run_pipeline(settings, ocr=fake)

    info = result["document_processing"]["perspective_correction"]
    assert info["candidate_accepted"] is False
    assert info["selected_source"] == "original"


def test_candidate_with_only_marginal_score_improvement_is_rejected(tmp_path):
    # Reproduces the ar_p02 production regression: the pre-perspective image
    # was already reliable (header + real data), and the corrected candidate
    # scored only marginally higher in the trial run. A marginal edge here
    # does not reliably predict the final (post-fine-deskew) result, so it
    # must not override an already-usable original.
    settings = _build_settings(tmp_path, _page_image_path(tmp_path))

    def plan(path):
        return _concat(HEADER_ROW, DATA_ROW)

    fake = FakeOCREngine(plan)
    result = run_pipeline(settings, ocr=fake)

    info = result["document_processing"]["perspective_correction"]
    assert info["candidate_accepted"] is False
    assert info["candidate_rejection_reason"] == "perspective_not_structurally_better"
    assert info["selected_source"] == "original"


def test_candidate_accepted_when_original_totally_fails(tmp_path):
    settings = _build_settings(tmp_path, _page_image_path(tmp_path))

    def plan(path):
        if "perspective_candidate" in path:
            return _concat(HEADER_ROW, DATA_ROW)
        return [], [], []

    fake = FakeOCREngine(plan)
    result = run_pipeline(settings, ocr=fake)

    info = result["document_processing"]["perspective_correction"]
    assert info["candidate_accepted"] is True


def test_rejected_candidate_preserves_original_as_final_pipeline_input(tmp_path):
    settings = _build_settings(tmp_path, _page_image_path(tmp_path))

    def plan(path):
        if "perspective_candidate" in path:
            return NO_HEADER_ROW
        return _concat(HEADER_ROW, DATA_ROW)

    fake = FakeOCREngine(plan)
    debug_sink: dict = {}
    run_pipeline(settings, ocr=fake, debug_sink=debug_sink)

    assert "perspective_candidate" not in debug_sink["ocr_input_path"]


def test_working_images_are_cleaned_up_when_save_debug_images_disabled(tmp_path):
    settings = _build_settings(tmp_path, _page_image_path(tmp_path))

    def plan(path):
        if "perspective_candidate" in path:
            return _concat(HEADER_ROW, DATA_ROW)
        return NO_HEADER_ROW

    fake = FakeOCREngine(plan)
    run_pipeline(settings, ocr=fake)

    working_images_dir = Path(settings.output_dir) / "working_images"
    assert not working_images_dir.exists()
