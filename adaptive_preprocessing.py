from __future__ import annotations

import hashlib
import time
from pathlib import Path
from typing import Any

from config.settings import AppSettings
from input.document_loader import load_document_as_tokens
from layout.header_detector import detect_header_columns
from layout.row_builder import build_table_rows
from postprocessing.row_postprocessor import postprocess_rows
from preprocessing import preprocess_document


ADAPTIVE_CANDIDATE_FILES = {
    "original": None,
    "resized_color": "01_resized.png",
    "gray": "07_warped_gray.png",
    "shadow_removed": "08_shadow_removed.png",
    "contrast_enhanced": "09_contrast_enhanced.png",
    "adaptive_threshold": "10_adaptive_threshold.png",
    "otsu_threshold": "11_otsu_threshold.png",
    "sharpened": "12_sharpened.png",
}

DEFAULT_ADAPTIVE_CANDIDATES = [
    ("original", None),
    ("resized_color", "01_resized.png"),
    ("gray", "07_warped_gray.png"),
    ("shadow_removed", "08_shadow_removed.png"),
    ("contrast_enhanced", "09_contrast_enhanced.png"),
    ("adaptive_threshold", "10_adaptive_threshold.png"),
    ("otsu_threshold", "11_otsu_threshold.png"),
    ("sharpened", "12_sharpened.png"),
]


def file_hash(path: str | Path) -> str:
    digest = hashlib.sha256()
    with Path(path).open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def warning_count(metadata: list[dict[str, Any]], *codes: str) -> int:
    wanted = set(codes)
    return sum(
        1
        for item in metadata
        if wanted & set(item.get("validation_warnings") or [])
    )


def build_score_components(candidate: dict[str, Any]) -> dict[str, float]:
    return {
        "structured_rows": candidate.get("structured_row_count", 0) * 12.0,
        "parseable_results": candidate.get("parseable_result_count", 0) * 8.0,
        "valid_ranges": candidate.get("valid_range_count", 0) * 4.0,
        "plausible_units": candidate.get("plausible_unit_count", 0) * 3.0,
        "header_detected": 15.0 if candidate.get("header_detected") else 0.0,
        "review_penalty": candidate.get("needs_review_row_count", 0) * -2.0,
        "rejected_penalty": candidate.get("rejected_row_count", 0) * -3.0,
        "multi_row_penalty": candidate.get("multi_row_token_count", 0) * -7.0,
        "critical_confidence_penalty": candidate.get("critical_confidence_field_count", 0) * -5.0,
        "malformed_field_penalty": candidate.get("malformed_field_count", 0) * -4.0,
        "field_alignment_penalty": candidate.get("field_alignment_warning_count", 0) * -4.0,
    }


def score_candidate(candidate: dict[str, Any]) -> dict[str, Any]:
    if not candidate.get("enabled", True) or candidate.get("error"):
        candidate["score_components"] = {"excluded": -1000000.0}
        candidate["score"] = -1000000.0
        candidate["candidate_score"] = candidate["score"]
        return candidate

    components = build_score_components(candidate)
    candidate["score_components"] = components
    candidate["score"] = round(sum(components.values()), 4)
    candidate["candidate_score"] = candidate["score"]
    return candidate


def select_best_candidate(candidates: list[dict[str, Any]]) -> dict[str, Any]:
    selectable = [candidate for candidate in candidates if candidate.get("enabled") and not candidate.get("error")]
    if not selectable:
        raise RuntimeError("Adaptive preprocessing failed: no candidate completed successfully.")

    return sorted(
        selectable,
        key=lambda candidate: (
            -float(candidate.get("score", -1000000.0)),
            -int(candidate.get("structured_row_count", 0)),
            int(candidate.get("multi_row_token_count", 0)),
            int(candidate.get("critical_confidence_field_count", 0)),
            int(candidate.get("candidate_order", 0)),
        ),
    )[0]


def summarize_candidate(
    *,
    candidate_id: str,
    preprocessing_step: str,
    candidate_order: int,
    image_path: str,
    tokens: list[Any],
    detection_result: dict[str, Any],
    rows: list[Any],
    postprocessing_metadata: list[dict[str, Any]],
) -> dict[str, Any]:
    statuses = [item.get("review_status") for item in postprocessing_metadata]
    parseable_result_count = 0
    valid_range_count = 0
    plausible_unit_count = 0
    for item in postprocessing_metadata:
        validation = item.get("field_validation") or {}
        result = validation.get("result") or {}
        reference = validation.get("reference_range") or {}
        unit = validation.get("unit") or {}
        if result.get("parsed") is not None:
            parseable_result_count += 1
        if str(reference.get("status") or "").startswith("valid"):
            valid_range_count += 1
        if unit.get("status") in {"valid", "unknown_plausible"}:
            plausible_unit_count += 1

    warnings = [
        warning
        for item in postprocessing_metadata
        for warning in (item.get("validation_warnings") or [])
    ]
    reconstruction = detection_result.get("row_reconstruction") or {}
    multi_row_summary = reconstruction.get("multi_row_token_safety") or {}

    candidate = {
        "candidate_id": candidate_id,
        "candidate_order": candidate_order,
        "preprocessing_step": preprocessing_step,
        "image_path": image_path,
        "enabled": True,
        "tokens": len(tokens),
        "token_count": len(tokens),
        "header_detected": bool(detection_result.get("found")),
        "reconstructed_row_count": len(rows),
        "structured_row_count": len(rows),
        "accepted_row_count": statuses.count("accepted"),
        "accepted_with_warnings_row_count": statuses.count("accepted_with_warnings"),
        "needs_review_row_count": statuses.count("needs_review"),
        "rejected_row_count": statuses.count("rejected"),
        "parseable_result_count": parseable_result_count,
        "valid_range_count": valid_range_count,
        "plausible_unit_count": plausible_unit_count,
        "low_confidence_field_count": sum(1 for warning in warnings if warning.startswith("low_")),
        "critical_confidence_field_count": sum(1 for warning in warnings if warning.startswith("critically_low_")),
        "critically_low_field_count": sum(1 for warning in warnings if warning.startswith("critically_low_")),
        "multi_row_token_count": int(multi_row_summary.get("multi_row_token_count") or 0),
        "malformed_field_count": sum(1 for warning in warnings if warning.startswith("malformed_") or warning == "unparseable_result"),
        "field_alignment_warning_count": warning_count(
            postprocessing_metadata,
            "field_alignment_suspected",
            "multi_row_token_detected",
        ),
        "selection_reason": "candidate_scored",
    }
    return score_candidate(candidate)


def run_candidate(
    *,
    candidate_id: str,
    preprocessing_step: str,
    candidate_order: int,
    image_path: str,
    settings: AppSettings,
    ocr: Any,
) -> dict[str, Any]:
    tokens = load_document_as_tokens(file_path=image_path, settings=settings, ocr=ocr)
    if not tokens:
        raise RuntimeError("No tokens extracted from candidate image.")
    detection_result = detect_header_columns(
        tokens=tokens,
        y_tolerance=settings.y_tolerance,
        min_score=settings.min_match_score,
    )
    rows = build_table_rows(detection_result)
    rows, postprocessing_metadata = postprocess_rows(rows)
    summary = summarize_candidate(
        candidate_id=candidate_id,
        preprocessing_step=preprocessing_step,
        candidate_order=candidate_order,
        image_path=image_path,
        tokens=tokens,
        detection_result=detection_result,
        rows=rows,
        postprocessing_metadata=postprocessing_metadata,
    )
    summary["_runtime"] = {
        "tokens": tokens,
        "detection_result": detection_result,
        "rows": rows,
        "postprocessing_metadata": postprocessing_metadata,
    }
    return summary


def configured_candidate_steps(settings: AppSettings) -> list[str]:
    steps = list(getattr(settings, "adaptive_preprocessing_candidate_steps", ()) or [])
    if not steps:
        steps = [step for step, _ in DEFAULT_ADAPTIVE_CANDIDATES]

    max_candidates = getattr(settings, "adaptive_preprocessing_max_candidates", None)
    if max_candidates is not None:
        steps = steps[:max(0, int(max_candidates))]
    return steps


def candidate_paths(original_image_path: str, preprocessing_dir: Path, settings: AppSettings) -> list[tuple[str, Path]]:
    paths = []
    for order, step_name in enumerate(configured_candidate_steps(settings)):
        if step_name not in ADAPTIVE_CANDIDATE_FILES:
            raise ValueError(f"Invalid adaptive preprocessing candidate: {step_name}")
        file_name = ADAPTIVE_CANDIDATE_FILES[step_name]
        if file_name is None:
            paths.append((step_name, Path(original_image_path)))
        else:
            path = preprocess_document(
                image_path=original_image_path,
                output_dir=preprocessing_dir,
                return_step=step_name,
                save_debug_images=getattr(settings, "save_debug_images", False),
                output_name=f"{order:02d}_{step_name}_ocr.png",
            )
            paths.append((step_name, path))
    return paths


def run_adaptive_preprocessing(
    *,
    settings: AppSettings,
    output_dir: Path,
    ocr: Any,
) -> dict[str, Any]:
    preprocessing_dir = output_dir / "preprocessing_steps"
    candidates: list[dict[str, Any]] = []
    seen_hashes: dict[str, str] = {}
    generated_candidate_paths: list[Path] = []

    for order, (step_name, path) in enumerate(candidate_paths(settings.image_path, preprocessing_dir, settings)):
        if Path(path) != Path(settings.image_path):
            generated_candidate_paths.append(Path(path))
        started_at = time.perf_counter()
        candidate_id = f"{order:02d}_{step_name}"
        candidate = {
            "candidate_id": candidate_id,
            "candidate_order": order,
            "preprocessing_step": step_name,
            "image_path": str(path),
            "enabled": True,
            "selection_reason": "candidate_pending",
        }
        try:
            image_hash = file_hash(path)
            if image_hash in seen_hashes:
                candidate.update(
                    {
                        "enabled": False,
                        "selection_reason": f"duplicate_image_hash:{seen_hashes[image_hash]}",
                    }
                )
                score_candidate(candidate)
                candidate["execution_seconds"] = round(time.perf_counter() - started_at, 4)
                candidates.append(candidate)
                continue
            seen_hashes[image_hash] = candidate_id

            evaluated = run_candidate(
                candidate_id=candidate_id,
                preprocessing_step=step_name,
                candidate_order=order,
                image_path=str(path),
                settings=settings,
                ocr=ocr,
            )
            evaluated["execution_seconds"] = round(time.perf_counter() - started_at, 4)
            candidates.append(evaluated)
        except Exception as exc:
            candidate.update(
                {
                    "enabled": False,
                    "error": f"{type(exc).__name__}: {exc}",
                    "selection_reason": "candidate_failed",
                    "execution_seconds": round(time.perf_counter() - started_at, 4),
                }
            )
            score_candidate(candidate)
            candidates.append(candidate)

    selected = select_best_candidate(candidates)
    selected["selection_reason"] = "highest_structural_score"
    if not getattr(settings, "save_debug_images", False):
        for path in generated_candidate_paths:
            try:
                path.unlink(missing_ok=True)
            except OSError:
                pass
        for candidate in candidates:
            if Path(candidate.get("image_path") or "") != Path(settings.image_path):
                candidate["image_path"] = None
        try:
            preprocessing_dir.rmdir()
        except OSError:
            pass

    return {
        "mode": "auto",
        "selected_candidate": selected,
        "candidates": candidates,
    }


def public_candidate_report(report: dict[str, Any]) -> dict[str, Any]:
    public_candidates = []
    for candidate in report.get("candidates") or []:
        public_candidates.append(
            {
                key: value
                for key, value in candidate.items()
                if key != "_runtime" and key != "candidate_order"
            }
        )
    selected = report["selected_candidate"]
    return {
        "mode": report.get("mode"),
        "selected_candidate_id": selected.get("candidate_id"),
        "selected_preprocessing_step": selected.get("preprocessing_step"),
        "selection_reason": selected.get("selection_reason"),
        "candidates": public_candidates,
    }
