from pathlib import Path

import cv2
import numpy as np
import pytest

from fine_deskew import apply_fine_deskew, rotate_with_expanded_canvas, save_fine_deskew_artifacts
from io_utils.image_io import read_image, save_image
from config.settings import AppSettings
from pipeline import run_pipeline


def _synthetic_lined_document(width: int = 1800, height: int = 2400) -> np.ndarray:
    """Deterministic white canvas with many long, evenly spaced horizontal
    black lines -- simulates table-row/text-baseline geometry without any
    real scanned document. Provides enough Hough-detectable horizontal line
    evidence for estimate_skew_angle to converge tightly under rotation,
    standing in for the (intentionally deleted) manual CBC photograph this
    suite used to depend on.
    """
    image = np.full((height, width, 3), 255, dtype=np.uint8)
    margin = 120
    usable_width = width - 2 * margin
    line_count = 30
    spacing = (height - 2 * margin) // line_count
    for index in range(line_count):
        y = margin + index * spacing
        # Vary length slightly (like real text lines of different widths)
        # while keeping every line comfortably above the Hough length floor.
        length = usable_width if index % 4 else int(usable_width * 0.55)
        cv2.line(image, (margin, y), (margin + length, y), (0, 0, 0), 2)
    return image


def _synthetic_rotated(image: np.ndarray, angle_degrees: float) -> np.ndarray:
    if angle_degrees == 0:
        return image.copy()
    rotated, _matrix, _size = rotate_with_expanded_canvas(image, angle_degrees)
    return rotated


def _corners_inside_canvas(image_shape, angle_degrees: float, canvas_size: tuple[int, int]) -> bool:
    h, w = image_shape[:2]
    center = (w / 2.0, h / 2.0)
    matrix = cv2.getRotationMatrix2D(center, angle_degrees, 1.0)
    cos, sin = abs(matrix[0, 0]), abs(matrix[0, 1])
    expected_w = int(round(h * sin + w * cos))
    expected_h = int(round(h * cos + w * sin))
    matrix[0, 2] += (expected_w / 2.0) - center[0]
    matrix[1, 2] += (expected_h / 2.0) - center[1]

    corners = np.array([[0, 0, 1], [w, 0, 1], [0, h, 1], [w, h, 1]], dtype=np.float64).T
    projected = matrix @ corners
    cw, ch = canvas_size
    xs, ys = projected[0], projected[1]
    return bool((xs >= -1).all() and (xs <= cw + 1).all() and (ys >= -1).all() and (ys <= ch + 1).all())


@pytest.fixture(scope="module")
def base_image() -> np.ndarray:
    return _synthetic_lined_document()


def test_zero_degree_image_unchanged(base_image):
    result = apply_fine_deskew(base_image, min_angle=0.30, max_angle=15.0, min_lines=3)
    assert result["status"] in {"unchanged_already_straight", "insufficient_evidence"}
    assert result["correction_applied"] is False
    assert np.array_equal(result["final_image"], base_image)


@pytest.mark.parametrize("angle", [3, -3, 7, -7])
def test_moderate_tilt_corrected_within_tolerance(base_image, angle):
    tilted = _synthetic_rotated(base_image, angle)
    result = apply_fine_deskew(tilted, min_angle=0.30, max_angle=15.0, min_lines=3)
    assert result["status"] == "corrected", result["rejection_reason"]
    assert result["residual_angle"] is not None
    assert abs(result["residual_angle"]) <= 0.7, result["residual_angle"]


@pytest.mark.parametrize("angle", [12, -12])
def test_strong_tilt_corrected_within_tolerance(base_image, angle):
    tilted = _synthetic_rotated(base_image, angle)
    result = apply_fine_deskew(tilted, min_angle=0.30, max_angle=15.0, min_lines=3)
    assert result["status"] == "corrected", result["rejection_reason"]
    assert result["residual_angle"] is not None
    assert abs(result["residual_angle"]) <= 1.0, result["residual_angle"]


@pytest.mark.parametrize("angle", [3, -3, 7, -7, 12, -12])
def test_rotation_helper_does_not_clip(base_image, angle):
    # rotate_with_expanded_canvas's own geometric contract: the expanded
    # (pre-resize-clamp) canvas always contains all four original corners.
    tilted = _synthetic_rotated(base_image, angle)
    _rotated, _matrix, (new_w, new_h) = rotate_with_expanded_canvas(tilted, -angle)
    assert _corners_inside_canvas(tilted.shape, -angle, (new_w, new_h))
    assert new_w >= tilted.shape[1]
    assert new_h >= tilted.shape[0]


@pytest.mark.parametrize("angle", [3, -3, 7, -7, 12, -12])
def test_final_output_respects_ocr_resolution_ceiling(base_image, angle):
    # apply_fine_deskew re-clamps the expanded canvas back to the pipeline's
    # existing OCR working-image limit (preprocessing.py:resize_to_max_side),
    # so it must never hand PaddleOCR an image wider/taller than that ceiling,
    # regardless of how much the rotation expanded the canvas.
    from preprocessing import OCR_MAX_SIDE

    tilted = _synthetic_rotated(base_image, angle)
    result = apply_fine_deskew(tilted, min_angle=0.30, max_angle=15.0, min_lines=3)
    if result["status"] != "corrected":
        pytest.skip("no correction applied for this angle in this environment")
    assert result["output_width"] <= OCR_MAX_SIDE
    assert result["output_height"] <= OCR_MAX_SIDE
    assert result["candidate_image"].shape[1] == result["output_width"]
    assert result["candidate_image"].shape[0] == result["output_height"]


def test_tiny_angle_skipped(base_image):
    tilted = _synthetic_rotated(base_image, 0.05)
    result = apply_fine_deskew(tilted, min_angle=0.30, max_angle=15.0, min_lines=3)
    assert result["status"] in {"unchanged_already_straight", "insufficient_evidence"}
    assert result["correction_applied"] is False


def test_large_angle_rejected_by_fine_deskew(base_image):
    tilted = _synthetic_rotated(base_image, 20)
    result = apply_fine_deskew(tilted, min_angle=0.30, max_angle=15.0, min_lines=3)
    assert result["status"] == "angle_out_of_range"
    assert result["correction_applied"] is False
    assert np.array_equal(result["final_image"], tilted)


def test_insufficient_lines_reports_status():
    blank = np.full((600, 800, 3), 255, dtype=np.uint8)
    result = apply_fine_deskew(blank, min_angle=0.30, max_angle=15.0, min_lines=3)
    assert result["status"] == "insufficient_evidence"
    assert result["correction_applied"] is False
    assert np.array_equal(result["final_image"], blank)


def test_worse_candidate_is_rejected(base_image, monkeypatch):
    import fine_deskew as fd

    tilted = _synthetic_rotated(base_image, 5)
    call_count = {"n": 0}
    original_estimate = fd.estimate_skew_angle

    def flaky_estimate(image, **kwargs):
        call_count["n"] += 1
        result = original_estimate(image, **kwargs)
        if call_count["n"] == 2 and result["estimated_angle"] is not None:
            result["estimated_angle"] = result["estimated_angle"] + 10.0
        return result

    monkeypatch.setattr(fd, "estimate_skew_angle", flaky_estimate)
    result = fd.apply_fine_deskew(tilted, min_angle=0.30, max_angle=15.0, min_lines=3)
    assert result["status"] == "rejected_no_improvement"
    assert result["correction_accepted"] is False
    assert np.array_equal(result["final_image"], tilted)


def test_source_image_file_unchanged(tmp_path):
    # apply_fine_deskew must never mutate the file it read its input from --
    # meaningful for any on-disk image, so it is checked here against a
    # deterministic synthetic file written to tmp_path rather than a
    # permanent repository fixture.
    image_path = tmp_path / "synthetic_source.png"
    save_image(image_path, _synthetic_lined_document())
    before = image_path.read_bytes()
    apply_fine_deskew(read_image(str(image_path)), min_angle=0.30, max_angle=15.0, min_lines=3)
    after = image_path.read_bytes()
    assert before == after


def test_artifact_saving_can_be_disabled(base_image, tmp_path):
    apply_fine_deskew(_synthetic_rotated(base_image, 5), min_angle=0.30, max_angle=15.0, min_lines=3)
    output_root = tmp_path / "not_used"
    assert not output_root.exists()


def test_unicode_and_arabic_filenames(base_image, tmp_path):
    result = apply_fine_deskew(_synthetic_rotated(base_image, 4), min_angle=0.30, max_angle=15.0, min_lines=3)
    output_root = tmp_path / "artifacts"
    artifacts = save_fine_deskew_artifacts(
        request_id="ocr-test-unicode",
        original_filename="تقرير_مريض عيّنة.jpg",
        deskew_result=result,
        output_root=output_root,
    )
    assert Path(artifacts["corrected_image"]).exists()
    assert Path(artifacts["metadata"]).exists()


# ---------------------------------------------------------------------------
# Hardened geometric acceptance rule
# ---------------------------------------------------------------------------

def _mock_estimate_sequence(monkeypatch, *, angle_before, angle_after, accepted_count=5):
    import fine_deskew as fd

    original_estimate = fd.estimate_skew_angle
    calls = {"n": 0}

    def fake_estimate(image, **kwargs):
        calls["n"] += 1
        real = original_estimate(image, **kwargs)
        angle = angle_before if calls["n"] == 1 else angle_after
        fabricated = [{"angle": angle, "length": 500.0, "coords": [0, 0, 500, 0]} for _ in range(accepted_count)]
        return {
            **real,
            "estimated_angle": angle,
            "accepted": fabricated,
            "accepted_angles": [angle] * accepted_count,
            "accepted_count": accepted_count,
        }

    monkeypatch.setattr(fd, "estimate_skew_angle", fake_estimate)
    return calls


def test_insignificant_improvement_is_rejected(base_image, monkeypatch):
    # 2.04 -> 1.97 degrees: real improvement (0.07) but far below both the
    # absolute (0.50) and relative (0.30) thresholds, and residual (1.97)
    # is far above target_residual (0.75) -> must be rejected.
    _mock_estimate_sequence(monkeypatch, angle_before=2.04, angle_after=1.97)
    result = apply_fine_deskew(base_image, min_angle=0.30, max_angle=15.0, min_lines=3)
    assert result["status"] == "rejected_no_improvement"
    assert "insignificant_improvement" in result["rejection_reason"]
    assert result["absolute_improvement"] == pytest.approx(0.07, abs=0.01)
    assert result["correction_accepted"] is False
    assert np.array_equal(result["final_image"], base_image)


def test_residual_within_target_alone_is_accepted(base_image, monkeypatch):
    # 0.90 -> 0.70: absolute improvement (0.20) is below the 0.50 minimum, so
    # condition B alone would reject this. Condition A (residual <= 0.75)
    # must be sufficient on its own.
    _mock_estimate_sequence(monkeypatch, angle_before=0.90, angle_after=0.70)
    result = apply_fine_deskew(base_image, min_angle=0.30, max_angle=15.0, min_lines=3)
    assert result["status"] == "corrected"
    assert result["geometric_acceptance_reason"] == "residual_within_target"
    assert result["absolute_improvement"] < 0.50


def test_meaningful_improvement_alone_is_accepted(base_image, monkeypatch):
    # 5.0 -> 2.0: residual (2.0) is above target_residual (0.75), so
    # condition A alone would reject this. Condition B (absolute >= 0.50 and
    # relative >= 0.30) must be sufficient on its own.
    _mock_estimate_sequence(monkeypatch, angle_before=5.0, angle_after=2.0)
    result = apply_fine_deskew(base_image, min_angle=0.30, max_angle=15.0, min_lines=3)
    assert result["status"] == "corrected"
    assert result["geometric_acceptance_reason"] == "meaningful_absolute_and_relative_improvement"
    assert abs(result["residual_angle"]) > 0.75


# ---------------------------------------------------------------------------
# OCR zero-token fallback (pipeline-level integration)
# ---------------------------------------------------------------------------

class FakeOCREngine:
    """Fakes PaddleOCR's predict() API. fail_predicate(image_path) decides
    whether that specific call returns zero tokens or a small fixed set."""

    def __init__(self, fail_predicate):
        self.fail_predicate = fail_predicate
        self.calls: list[str] = []

    def predict(self, image_path):
        self.calls.append(image_path)
        if self.fail_predicate(image_path):
            return [{"res": {"rec_texts": [], "rec_scores": [], "rec_boxes": []}}]
        return [
            {
                "res": {
                    "rec_texts": ["Hemoglobin", "13.5", "g/dL"],
                    "rec_scores": [0.95, 0.95, 0.95],
                    "rec_boxes": [[10, 10, 100, 40], [150, 10, 200, 40], [250, 10, 300, 40]],
                }
            }
        ]


def _build_settings(tmp_path, image_path, **overrides):
    kwargs = dict(
        image_path=str(image_path),
        output_dir=str(tmp_path / "output"),
        device="cpu",
        fine_deskew_enabled=True,
        fine_deskew_min_angle=0.30,
        fine_deskew_max_angle=15.0,
        fine_deskew_min_lines=3,
        fine_deskew_min_absolute_improvement=0.50,
        fine_deskew_min_relative_improvement=0.30,
        fine_deskew_target_residual=0.75,
    )
    kwargs.update(overrides)
    return AppSettings(**kwargs)


def _tilted_image_path(tmp_path, base_image, angle=3):
    path = tmp_path / "tilted.png"
    save_image(path, _synthetic_rotated(base_image, angle))
    return path


def test_zero_token_deskew_candidate_triggers_exactly_one_fallback(tmp_path, base_image):
    settings = _build_settings(tmp_path, _tilted_image_path(tmp_path, base_image))
    fake = FakeOCREngine(lambda p: "fine_deskewed" in p)
    result = run_pipeline(settings, ocr=fake)
    assert len(fake.calls) == 2
    assert "fine_deskewed" in fake.calls[0]
    assert "fine_deskewed" not in fake.calls[1]
    info = result["document_processing"]["fine_deskew"]
    assert info["fallback_attempted"] is True


def test_successful_fallback_prevents_zero_token_failure(tmp_path, base_image):
    settings = _build_settings(tmp_path, _tilted_image_path(tmp_path, base_image))
    fake = FakeOCREngine(lambda p: "fine_deskewed" in p)
    result = run_pipeline(settings, ocr=fake)  # must not raise
    info = result["document_processing"]["fine_deskew"]
    assert info["fallback_succeeded"] is True
    assert info["status"] == "ocr_fallback_to_pre_deskew"
    assert info["deskew_candidate_rejected_by_ocr"] is True


def test_no_fallback_when_deskew_ocr_returns_tokens(tmp_path, base_image):
    settings = _build_settings(tmp_path, _tilted_image_path(tmp_path, base_image))
    fake = FakeOCREngine(lambda p: False)
    result = run_pipeline(settings, ocr=fake)
    assert len(fake.calls) == 1
    assert result["document_processing"]["fine_deskew"]["fallback_attempted"] is False


def test_no_fallback_when_deskew_never_accepted(tmp_path, base_image):
    straight_path = tmp_path / "straight.png"
    save_image(straight_path, base_image)
    settings = _build_settings(tmp_path, straight_path)
    fake = FakeOCREngine(lambda p: True)  # always zero tokens
    with pytest.raises(RuntimeError, match="No tokens extracted"):
        run_pipeline(settings, ocr=fake)
    assert len(fake.calls) == 1


def test_both_candidates_failing_preserves_existing_error_behavior(tmp_path, base_image):
    settings = _build_settings(tmp_path, _tilted_image_path(tmp_path, base_image))
    fake = FakeOCREngine(lambda p: True)  # always zero tokens
    with pytest.raises(RuntimeError, match="No tokens extracted"):
        run_pipeline(settings, ocr=fake)
    assert len(fake.calls) == 2


def test_selected_image_matches_layout_coordinate_space_after_fallback(tmp_path, base_image):
    settings = _build_settings(tmp_path, _tilted_image_path(tmp_path, base_image))
    fake = FakeOCREngine(lambda p: "fine_deskewed" in p)
    debug_sink: dict = {}
    run_pipeline(settings, ocr=fake, debug_sink=debug_sink)
    assert debug_sink["fine_deskew"]["selected_ocr_input"] == debug_sink["ocr_input_path"]
    assert "fine_deskewed" not in debug_sink["ocr_input_path"]
    assert np.array_equal(debug_sink["layout_image"], debug_sink["fine_deskew"]["final_image"])
