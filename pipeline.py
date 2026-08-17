import json
from pathlib import Path
from time import perf_counter
from typing import Any

from config.settings import AppSettings
from adaptive_preprocessing import public_candidate_report, run_adaptive_preprocessing, run_candidate
from exporters.json_exporter import (
    prepare_detection_result_for_json,
    rows_to_json,
    token_to_dict,
)
from exporters.html_exporter import full_result_to_html_table
from input.document_loader import load_document_as_tokens
from input.file_detector import detect_file_type
from input.pdf_loader import (
    PdfProcessingError,
    classify_pdf_page,
    document_classification,
    extract_tokens_from_pdf_page,
    open_validated_pdf,
    pdf_limits_from_settings,
    render_and_ocr_page,
    validate_pdf_input,
)
from fine_deskew import apply_fine_deskew
from perspective import run_perspective_correction
from io_utils.image_io import read_image, save_image
from layout.header_detector import detect_header_columns
from layout.row_builder import build_table_rows
from layout.text_direction import classify_text_script, direction_from_tokens
from preprocessing import preprocess_document
from visualization.drawer import (
    draw_columns_and_rows,
    draw_detected_columns,
    draw_table_rows,
)
from postprocessing.row_postprocessor import postprocess_rows
from quality.review_queue import build_review_queue
from quality.scoring import annotate_rows_with_quality, build_document_quality, build_page_quality


# A perspective candidate is only ever kept over an already-usable original
# when the trial-OCR structural score improvement is large enough to not be
# noise. The trial score is computed BEFORE fine deskew runs, so a marginal
# delta here does not reliably predict the final (post-fine-deskew) result --
# observed empirically: an accepted candidate at a ~5% relative score
# improvement (280 -> 294) still lost two previously-correct values after the
# rest of the pipeline ran. Both an absolute and a relative floor are
# required so a genuinely large improvement (e.g. recovering a lost header
# entirely) is still accepted regardless of the original's score magnitude.
PERSPECTIVE_MIN_SCORE_MARGIN_ABSOLUTE = 20.0
PERSPECTIVE_MIN_SCORE_MARGIN_RELATIVE = 0.15


def build_validation_summary(rows: list[Any], postprocessing_metadata: list[dict[str, Any]]) -> dict[str, int]:
    summary = {
        "accepted_row_count": 0,
        "accepted_with_warnings_count": 0,
        "needs_review_row_count": 0,
        "rejected_row_count": 0,
        "unparseable_result_count": 0,
        "malformed_range_count": 0,
        "low_confidence_field_count": 0,
        "unknown_unit_count": 0,
        "unresolved_test_count": 0,
    }
    for item in postprocessing_metadata:
        status = item.get("review_status")
        if status == "accepted":
            summary["accepted_row_count"] += 1
        elif status == "accepted_with_warnings":
            summary["accepted_with_warnings_count"] += 1
        elif status == "needs_review":
            summary["needs_review_row_count"] += 1
        elif status == "rejected":
            summary["rejected_row_count"] += 1

        warnings = set(item.get("validation_warnings") or [])
        if "unparseable_result" in warnings:
            summary["unparseable_result_count"] += 1
        if "malformed_reference_range" in warnings:
            summary["malformed_range_count"] += 1
        if any("low_" in warning or "critically_low_" in warning for warning in warnings):
            summary["low_confidence_field_count"] += 1
        if "unknown_unit" in warnings:
            summary["unknown_unit_count"] += 1
        if "unresolved_test_name" in warnings:
            summary["unresolved_test_count"] += 1
    return summary


def build_text_direction_summary(tokens: list[Any]) -> dict[str, Any]:
    counts = {
        "arabic_token_count": 0,
        "latin_token_count": 0,
        "numeric_token_count": 0,
        "neutral_token_count": 0,
        "mixed_token_count": 0,
    }
    for token in tokens:
        script = classify_text_script(getattr(token, "text", ""))
        counts[f"{script}_token_count"] += 1
    return {
        "document_direction": direction_from_tokens(tokens),
        **counts,
    }


def process_tokens_to_rows(tokens: list[Any], settings: AppSettings) -> tuple[dict[str, Any], list[Any], list[Any], list[dict[str, Any]]]:
    detection_result = detect_header_columns(
        tokens=tokens,
        y_tolerance=settings.y_tolerance,
        min_score=settings.min_match_score,
    )
    raw_rows = build_table_rows(detection_result)
    rows, postprocessing_metadata = postprocess_rows(raw_rows)
    rows = annotate_rows_with_quality(rows)
    return detection_result, raw_rows, rows, postprocessing_metadata


def generate_annotated_debug_images(
    *,
    image: Any,
    detection_result: dict[str, Any],
    rows: list[Any],
    settings: AppSettings,
    output_dir: Path,
) -> dict[str, Path]:
    """Draw and persist the three basic annotated images against whichever
    raster the OCR tokens actually came from -- a direct image upload or a
    rendered PDF page -- so the drawing coordinate space always matches the
    coordinate space the tokens/rows were built in. Never keyed on the
    original upload's file extension.
    """
    output_dir.mkdir(parents=True, exist_ok=True)
    written: dict[str, Path] = {}

    annotated_columns = draw_detected_columns(
        image,
        detection_result,
        draw_column_bounds=settings.draw_column_bounds,
    )
    annotated_columns_path = output_dir / "annotated_columns.png"
    save_image(annotated_columns_path, annotated_columns)
    written["annotated_columns"] = annotated_columns_path

    annotated_rows = draw_table_rows(image, rows)
    annotated_rows_path = output_dir / "annotated_rows.png"
    save_image(annotated_rows_path, annotated_rows)
    written["annotated_rows"] = annotated_rows_path

    annotated_all = draw_columns_and_rows(
        image,
        detection_result,
        rows,
        draw_column_bounds=settings.draw_column_bounds,
        draw_row_boxes=settings.draw_row_boxes,
    )
    annotated_all_path = output_dir / "annotated_columns_and_rows.png"
    save_image(annotated_all_path, annotated_all)
    written["annotated_columns_and_rows"] = annotated_all_path

    return written


def apply_pdf_row_provenance(
    rows: list[Any],
    *,
    page_number: int,
    page_status: str,
    page_classification: str,
    source_type: str,
    source_page_width: float,
    source_page_height: float,
) -> None:
    for index, row in enumerate(rows, start=1):
        row.row_id = f"page-{page_number:04d}-row-{index:04d}"
        metadata = dict(row.merge_metadata or {})
        metadata.update(
            {
                "page_number": page_number,
                "source_type": source_type,
                "source_document_type": "pdf",
                "source_page_width": source_page_width,
                "source_page_height": source_page_height,
                "page_classification": page_classification,
                "page_status": page_status,
            }
        )
        row.merge_metadata = metadata


def safe_page_error(exc: Exception) -> dict[str, Any]:
    if isinstance(exc, PdfProcessingError):
        return exc.to_dict()
    return {"code": "pdf_page_processing_failed", "message": str(exc), "details": {"error_type": type(exc).__name__}}


def run_pdf_pipeline(settings: AppSettings, ocr=None, debug_sink: dict[str, Any] | None = None) -> dict[str, Any]:
    output_dir = Path(settings.output_dir)
    output_dir.mkdir(parents=True, exist_ok=True)
    validation = validate_pdf_input(settings.image_path, settings)
    limits = pdf_limits_from_settings(settings)
    pages = []
    all_rows = []
    all_tokens = []
    all_postprocessing = []
    failed_page_count = 0
    successful_page_count = 0
    total_rendered_pixels = 0

    with open_validated_pdf(settings.image_path, settings) as doc:
        for page_index, page in enumerate(doc):
            page_number = page_index + 1
            page_started = perf_counter()
            page_info = classify_pdf_page(page, page_number)
            page_classification = page_info["classification"]
            page_record: dict[str, Any] = {
                "page_number": page_number,
                "classification": page_classification,
                "classification_confidence": page_info.get("classification_confidence"),
                "classification_evidence": page_info.get("evidence"),
                "status": "failed",
                "extraction_strategy": None,
                "token_count": 0,
                "row_count": 0,
                "warnings": [],
                "errors": [],
            }
            try:
                if page_classification == "empty":
                    page_record["status"] = "skipped_empty"
                    page_record["extraction_strategy"] = "none_empty_page"
                    continue

                page_ocr_image = None
                if page_classification in {"native_text", "mixed_content"}:
                    page_tokens = extract_tokens_from_pdf_page(
                        page=page,
                        page_index=page_index,
                        page_classification=page_classification,
                    )
                    page_record["extraction_strategy"] = "pdf_native_text"
                    if page_classification == "mixed_content":
                        page_record["warnings"].append("mixed_content_native_text_selected")
                else:
                    page_tokens, render_diagnostics, page_ocr_image = render_and_ocr_page(
                        page=page,
                        page_number=page_number,
                        settings=settings,
                        ocr=ocr,
                        output_dir=output_dir / "pdf_pages",
                        page_classification=page_classification,
                        limits=limits,
                    )
                    page_record["extraction_strategy"] = "ocr_rasterized_pdf"
                    page_record["rendering"] = render_diagnostics
                    rendered_path = output_dir / "pdf_pages" / f"page_{page_number:04d}" / f"page_{page_number:04d}.png"
                    if rendered_path.exists():
                        try:
                            image = read_image(str(rendered_path))
                            total_rendered_pixels += int(image.shape[0] * image.shape[1])
                            if total_rendered_pixels > limits.max_total_rendered_pixels:
                                raise PdfProcessingError(
                                    "pdf_resource_limit_exceeded",
                                    "Total rendered pixels exceeded configured document limit.",
                                    {"max_total_rendered_pixels": limits.max_total_rendered_pixels},
                                )
                        except PdfProcessingError:
                            raise
                        except Exception:
                            pass

                page_record["token_count"] = len(page_tokens)
                all_tokens.extend(page_tokens)
                if not page_tokens:
                    page_record["status"] = "skipped_empty"
                    continue

                detection_result, raw_rows, rows, postprocessing_metadata = process_tokens_to_rows(page_tokens, settings)
                page_status = "success" if detection_result.get("found") else "partial"
                source_type = page_record["extraction_strategy"] or "unknown"
                evidence = page_info.get("evidence") or {}
                apply_pdf_row_provenance(
                    rows,
                    page_number=page_number,
                    page_status=page_status,
                    page_classification=page_classification,
                    source_type=source_type,
                    source_page_width=float(evidence.get("page_width") or page.rect.width),
                    source_page_height=float(evidence.get("page_height") or page.rect.height),
                )
                for item in postprocessing_metadata:
                    item["page_number"] = page_number
                    item["page_classification"] = page_classification
                    item["source_type"] = source_type

                page_record.update(
                    {
                        "status": page_status,
                        "header_detected": bool(detection_result.get("found")),
                        "row_count": len(rows),
                        "rows": rows_to_json(rows),
                        "postprocessing": postprocessing_metadata,
                        "header_detection": prepare_detection_result_for_json(detection_result),
                    }
                )
                if page_ocr_image is not None:
                    page_dir = output_dir / "pdf_pages" / f"page_{page_number:04d}"
                    if getattr(settings, "save_debug_images", False):
                        generate_annotated_debug_images(
                            image=page_ocr_image,
                            detection_result=detection_result,
                            rows=rows,
                            settings=settings,
                            output_dir=page_dir,
                        )
                    if debug_sink is not None:
                        debug_sink.setdefault("pages", []).append(
                            {
                                "page_number": page_number,
                                "layout_image": page_ocr_image,
                                "detection_result": detection_result,
                                "tokens": page_tokens,
                                "raw_rows": raw_rows,
                                "final_rows": rows,
                                "postprocessing_metadata": postprocessing_metadata,
                                "y_tolerance": settings.y_tolerance,
                                "min_match_score": settings.min_match_score,
                                "preprocessing_used": bool(settings.use_preprocessing),
                                "preprocessing_step": settings.preprocessing_step if settings.use_preprocessing else None,
                                "ocr_input_path": render_diagnostics.get("ocr_image_path"),
                                "original_input_path": f"{settings.image_path}#page={page_number}",
                            }
                        )

                all_rows.extend(rows)
                all_postprocessing.extend(postprocessing_metadata)
                successful_page_count += 1
            except Exception as exc:
                failed_page_count += 1
                page_record["status"] = "failed"
                page_record["errors"].append(safe_page_error(exc))
            finally:
                page_record["processing_seconds"] = round(perf_counter() - page_started, 4)
                pages.append(page_record)

    page_classes = [page.get("classification", "failed") for page in pages]
    for page in pages:
        if "page_quality" not in page:
            page["page_quality"] = build_page_quality(page)

    if failed_page_count and successful_page_count:
        document_status = "partial"
    elif failed_page_count and not successful_page_count:
        document_status = "failed"
    else:
        document_status = "success"

    full_result = {
        "input_path": settings.image_path,
        "ocr_input_path": settings.image_path,
        "input_type": "pdf",
        "document_type": "pdf",
        "document_status": document_status,
        "page_count": validation["page_count"],
        "successful_page_count": successful_page_count,
        "failed_page_count": failed_page_count,
        "classification": document_classification(page_classes),
        "preprocessing_used": False,
        "preprocessing_step": None,
        "pdf_validation": validation,
        "pdf_diagnostics": {
            "parser": "pymupdf",
            "render_dpi": limits.render_dpi,
            "resource_limits": limits.__dict__,
            "total_rendered_pixels": total_rendered_pixels,
        },
        "pages": pages,
        "rows": rows_to_json(all_rows),
        "postprocessing": all_postprocessing,
        "validation_summary": build_validation_summary(all_rows, all_postprocessing),
        "text_direction_summary": build_text_direction_summary(all_tokens),
    }
    full_result["document_quality"] = build_document_quality(full_result)
    full_result["review_queue"] = build_review_queue(full_result)

    result_json_path = output_dir / "table_rows_result.json"
    result_json_path.write_text(json.dumps(full_result, ensure_ascii=False, indent=2), encoding="utf-8")
    tokens_path = output_dir / "ocr_tokens.json"
    tokens_path.write_text(json.dumps([token_to_dict(t) for t in all_tokens], ensure_ascii=False, indent=2), encoding="utf-8")
    html_path = output_dir / "table_rows_result.html"
    full_result_to_html_table(full_result=full_result, output_path=html_path)
    print(f"Saved PDF JSON result to: {result_json_path}")
    print(f"Saved PDF tokens to: {tokens_path}")
    print(f"Saved PDF HTML table to: {html_path}")
    return full_result


def run_pipeline(settings: AppSettings, ocr=None, debug_sink: dict[str, Any] | None = None) -> dict[str, Any]:
    output_dir = Path(settings.output_dir)
    output_dir.mkdir(parents=True, exist_ok=True)

    original_input_path = settings.image_path

    file_type = detect_file_type(settings.image_path)
    if file_type == "pdf":
        return run_pdf_pipeline(settings, ocr=ocr, debug_sink=debug_sink)
    is_image = file_type == "image"

    image = None
    adaptive_report = None
    adaptive_report_path = None
    perspective_result = None
    deskew_result = None
    deskew_accepted = False
    pre_deskew_ocr_path = None
    generated_working_images: list[Path] = []

    # المسار الذي سيستخدمه OCR فعلياً
    # بالبداية يكون نفس الملف الأصلي
    ocr_input_path = settings.image_path

    if is_image:
        print("Input is image.")

        if settings.use_preprocessing and settings.preprocessing_step == "auto":
            print("Running adaptive preprocessing before OCR...")
            adaptive_report = run_adaptive_preprocessing(
                settings=settings,
                output_dir=output_dir,
                ocr=ocr,
            )
            selected_candidate = adaptive_report["selected_candidate"]
            selected_runtime = selected_candidate["_runtime"]
            ocr_input_path = selected_candidate["image_path"]
            tokens = selected_runtime["tokens"]
            detection_result = selected_runtime["detection_result"]
            rows = selected_runtime["rows"]
            postprocessing_metadata = selected_runtime["postprocessing_metadata"]
            adaptive_report_path = output_dir / "adaptive_preprocessing_report.json"
            adaptive_report_path.write_text(
                json.dumps(public_candidate_report(adaptive_report), ensure_ascii=False, indent=2),
                encoding="utf-8",
            )
            print(f"Adaptive preprocessing selected: {selected_candidate['preprocessing_step']}")
            print(f"Saved adaptive preprocessing report to: {adaptive_report_path}")

        elif settings.use_preprocessing:
            print("Running preprocessing before OCR...")

            preprocessing_dir = output_dir / "working_images"

            preprocessed_path = preprocess_document(
                image_path=settings.image_path,
                output_dir=preprocessing_dir,
                return_step=settings.preprocessing_step,
                save_debug_images=getattr(settings, "save_debug_images", False),
            )

            ocr_input_path = str(preprocessed_path)
            pre_deskew_ocr_path = ocr_input_path
            generated_working_images.append(preprocessed_path)
            print(f"OCR will use preprocessed image: {ocr_input_path}")

            if getattr(settings, "perspective_enabled", False):
                print("Running perspective correction before OCR...")
                pre_perspective_image = read_image(ocr_input_path)
                perspective_result = run_perspective_correction(pre_perspective_image, settings=settings)
                print(
                    f"Perspective correction status={perspective_result['status']} "
                    f"method={perspective_result['method']} "
                    f"rejection_reason={perspective_result['rejection_reason']}"
                )

                if perspective_result["status"] == "candidate_generated":
                    candidate_path = preprocessing_dir / "perspective_candidate.png"
                    save_image(candidate_path, perspective_result["candidate_image"])
                    generated_working_images.append(candidate_path)
                    perspective_result["candidate_ocr_attempted"] = True

                    # Candidate safety: a perspective candidate is only ever
                    # kept if it is demonstrably at least as structurally
                    # reliable as the pre-perspective image -- never accepted
                    # on geometry alone. Reuses the same trial-OCR + scoring
                    # machinery adaptive preprocessing already uses to compare
                    # candidates, rather than inventing a second scoring model.
                    original_summary = None
                    candidate_summary = None
                    original_error = None
                    candidate_error = None

                    try:
                        original_summary = run_candidate(
                            candidate_id="pre_perspective",
                            preprocessing_step="pre_perspective",
                            candidate_order=0,
                            image_path=ocr_input_path,
                            settings=settings,
                            ocr=ocr,
                        )
                    except Exception as exc:
                        original_error = f"{type(exc).__name__}: {exc}"

                    try:
                        candidate_summary = run_candidate(
                            candidate_id="perspective_corrected",
                            preprocessing_step=perspective_result["method"],
                            candidate_order=1,
                            image_path=str(candidate_path),
                            settings=settings,
                            ocr=ocr,
                        )
                    except Exception as exc:
                        candidate_error = f"{type(exc).__name__}: {exc}"

                    accept_candidate = False
                    candidate_rejection_reason = None

                    if candidate_error is not None:
                        candidate_rejection_reason = f"candidate_ocr_failed:{candidate_error}"
                    elif original_error is not None:
                        # The pre-perspective image produced nothing usable at
                        # all but the corrected candidate did -- perspective
                        # correction clearly helped here, so keep it.
                        accept_candidate = True
                    elif original_summary["header_detected"] and not candidate_summary["header_detected"]:
                        candidate_rejection_reason = "perspective_lost_reliable_header"
                    else:
                        required_margin = max(
                            PERSPECTIVE_MIN_SCORE_MARGIN_ABSOLUTE,
                            abs(original_summary["score"]) * PERSPECTIVE_MIN_SCORE_MARGIN_RELATIVE,
                        )
                        if candidate_summary["score"] >= original_summary["score"] + required_margin:
                            accept_candidate = True
                        else:
                            candidate_rejection_reason = "perspective_not_structurally_better"

                    perspective_result["original_structural_score"] = (
                        original_summary["score"] if original_summary is not None else None
                    )
                    perspective_result["candidate_structural_score"] = (
                        candidate_summary["score"] if candidate_summary is not None else None
                    )
                    perspective_result["candidate_accepted"] = accept_candidate
                    perspective_result["candidate_rejection_reason"] = candidate_rejection_reason

                    if accept_candidate:
                        perspective_result["selected_source"] = perspective_result["method"]
                        perspective_result["final_image"] = perspective_result["candidate_image"]
                        ocr_input_path = str(candidate_path)
                        pre_deskew_ocr_path = ocr_input_path
                        print(
                            f"Perspective candidate accepted (source={perspective_result['method']}); "
                            f"OCR will use perspective-corrected image: {ocr_input_path}"
                        )
                    else:
                        perspective_result["selected_source"] = "original"
                        perspective_result["final_image"] = perspective_result["before_image"]
                        print(f"Perspective candidate rejected ({candidate_rejection_reason}); keeping original image.")

                if debug_sink is not None:
                    debug_sink["perspective"] = perspective_result

            if getattr(settings, "fine_deskew_enabled", False):
                print("Running fine rotational deskew...")
                pre_deskew_image = read_image(ocr_input_path)
                deskew_result = apply_fine_deskew(
                    pre_deskew_image,
                    min_angle=getattr(settings, "fine_deskew_min_angle", 0.30),
                    max_angle=getattr(settings, "fine_deskew_max_angle", 15.0),
                    min_lines=getattr(settings, "fine_deskew_min_lines", 3),
                    min_absolute_improvement=getattr(settings, "fine_deskew_min_absolute_improvement", 0.50),
                    min_relative_improvement=getattr(settings, "fine_deskew_min_relative_improvement", 0.30),
                    target_residual=getattr(settings, "fine_deskew_target_residual", 0.75),
                )
                print(
                    f"Fine deskew status={deskew_result['status']} "
                    f"estimated_angle={deskew_result['estimated_angle']} "
                    f"applied_rotation={deskew_result['applied_rotation']} "
                    f"residual_angle={deskew_result['residual_angle']} "
                    f"absolute_improvement={deskew_result['absolute_improvement']} "
                    f"relative_improvement={deskew_result['relative_improvement']} "
                    f"acceptance_reason={deskew_result['geometric_acceptance_reason']}"
                )
                if deskew_result["status"] == "corrected":
                    deskew_accepted = True
                    deskewed_path = preprocessing_dir / "fine_deskewed_for_ocr.png"
                    save_image(deskewed_path, deskew_result["final_image"])
                    ocr_input_path = str(deskewed_path)
                    generated_working_images.append(deskewed_path)
                    print(f"OCR will use fine-deskewed image: {ocr_input_path}")
                if debug_sink is not None:
                    debug_sink["fine_deskew"] = deskew_result

        else:
            print("Preprocessing disabled. OCR will use original image.")

        if getattr(settings, "save_debug_images", False) or debug_sink is not None:
            print("Reading OCR image for debug annotation...")
            image = read_image(ocr_input_path)

    else:
        print(f"Input is {file_type}. Skipping image preprocessing and annotation drawing.")

    if adaptive_report is None:
        print("Loading document as tokens...")
        fallback_attempted = False
        fallback_succeeded = False
        deskewed_token_count = None
        fallback_token_count = None

        if deskew_accepted:
            # Only the geometrically-accepted case ever attempts a second OCR
            # pass. Deskew disabled, geometrically rejected, and normal
            # first-pass success all fall straight through the else branch
            # below with exactly one OCR call, unchanged from before.
            try:
                tokens = load_document_as_tokens(file_path=ocr_input_path, settings=settings, ocr=ocr)
                if not tokens:
                    raise RuntimeError("No tokens extracted from input file.")
                deskewed_token_count = len(tokens)
            except RuntimeError as deskew_ocr_error:
                print(
                    f"OCR on fine-deskewed image failed ({deskew_ocr_error}); "
                    "retrying once with the pre-deskew image."
                )
                deskewed_token_count = 0
                fallback_attempted = True
                tokens = load_document_as_tokens(file_path=pre_deskew_ocr_path, settings=settings, ocr=ocr)
                if not tokens:
                    raise RuntimeError("No tokens extracted from input file.") from deskew_ocr_error
                fallback_succeeded = True
                fallback_token_count = len(tokens)
                ocr_input_path = pre_deskew_ocr_path
                if image is not None:
                    image = pre_deskew_image
                if deskew_result is not None:
                    deskew_result["status"] = "ocr_fallback_to_pre_deskew"
                    deskew_result["final_image"] = pre_deskew_image
                    deskew_result["deskew_candidate_rejected_by_ocr"] = True
                print(f"Fallback succeeded: using pre-deskew image with {fallback_token_count} tokens.")
        else:
            tokens = load_document_as_tokens(file_path=ocr_input_path, settings=settings, ocr=ocr)
            if not tokens:
                raise RuntimeError("No tokens extracted from input file.")

        if deskew_result is not None:
            if deskewed_token_count is not None:
                deskew_result["deskewed_token_count"] = deskewed_token_count
            deskew_result["fallback_token_count"] = fallback_token_count
            deskew_result["fallback_attempted"] = fallback_attempted
            deskew_result["fallback_succeeded"] = fallback_succeeded
            deskew_result["selected_ocr_input"] = ocr_input_path
            deskew_result["final_deskew_status"] = deskew_result["status"]

        for path in generated_working_images:
            try:
                path.unlink(missing_ok=True)
            except OSError:
                pass
        if not getattr(settings, "save_debug_images", False):
            try:
                (output_dir / "working_images").rmdir()
            except OSError:
                pass

        print(f"Tokens found: {len(tokens)}")

        print("Detecting header columns...")
        detection_result = detect_header_columns(
            tokens=tokens,
            y_tolerance=settings.y_tolerance,
            min_score=settings.min_match_score,
        )

        if not detection_result["found"]:
            print("No header detected.")
        else:
            print("Header detected:")
            print(detection_result["header_line"]["text"])

        print("Building table rows...")
        raw_rows = build_table_rows(detection_result)

        print(f"Rows found: {len(raw_rows)}")

        print("Postprocessing rows...")
        rows, postprocessing_metadata = postprocess_rows(raw_rows)
        rows = annotate_rows_with_quality(rows)
        print("Postprocessing finished.")
        if debug_sink is not None:
            debug_sink["raw_rows"] = raw_rows
    else:
        print(f"Tokens found: {len(tokens)}")
        print(f"Rows found: {len(rows)}")
        if debug_sink is not None:
            debug_sink["raw_rows"] = rows
        rows = annotate_rows_with_quality(rows)

    full_result = {
        "input_path": original_input_path,
        "ocr_input_path": ocr_input_path,
        "input_type": file_type,
        "preprocessing_used": bool(is_image and settings.use_preprocessing),
        "preprocessing_step": settings.preprocessing_step if is_image and settings.use_preprocessing else None,
        "document_processing": {
            "preprocessing_mode": "adaptive" if adaptive_report is not None else ("fixed" if is_image and settings.use_preprocessing else "disabled"),
            "selected_candidate": (
                {
                    "candidate_id": adaptive_report["selected_candidate"].get("candidate_id"),
                    "preprocessing_step": adaptive_report["selected_candidate"].get("preprocessing_step"),
                    "image_path": adaptive_report["selected_candidate"].get("image_path") if getattr(settings, "save_debug_images", False) else None,
                    "score": adaptive_report["selected_candidate"].get("score"),
                }
                if adaptive_report is not None
                else None
            ),
            "selection_reason": adaptive_report["selected_candidate"].get("selection_reason") if adaptive_report is not None else None,
            "candidate_report_path": str(adaptive_report_path) if adaptive_report_path is not None else None,
            "perspective_correction": (
                {
                    "enabled": True,
                    "status": perspective_result["status"],
                    "method": perspective_result["method"],
                    "rejection_reason": perspective_result["rejection_reason"],
                    "input_width": perspective_result["input_width"],
                    "input_height": perspective_result["input_height"],
                    "candidate_width": perspective_result["candidate_width"],
                    "candidate_height": perspective_result["candidate_height"],
                    "geometric_validation": perspective_result["geometric_validation"],
                    "uvdoc_attempted": perspective_result["uvdoc_attempted"],
                    "uvdoc_available": perspective_result["uvdoc_available"],
                    "candidate_ocr_attempted": perspective_result["candidate_ocr_attempted"],
                    "candidate_accepted": perspective_result["candidate_accepted"],
                    "candidate_rejection_reason": perspective_result["candidate_rejection_reason"],
                    "selected_source": perspective_result["selected_source"],
                    "original_structural_score": perspective_result["original_structural_score"],
                    "candidate_structural_score": perspective_result["candidate_structural_score"],
                }
                if perspective_result is not None
                else {"enabled": bool(getattr(settings, "perspective_enabled", False))}
            ),
            "fine_deskew": (
                {
                    "enabled": True,
                    "status": deskew_result["status"],
                    "estimated_angle": deskew_result["estimated_angle"],
                    "applied_rotation": deskew_result["applied_rotation"],
                    "residual_angle": deskew_result["residual_angle"],
                    "accepted_line_count": deskew_result["accepted_line_count"],
                    "correction_applied": deskew_result["correction_applied"],
                    "correction_accepted": deskew_result["correction_accepted"],
                    "absolute_improvement": deskew_result["absolute_improvement"],
                    "relative_improvement": deskew_result["relative_improvement"],
                    "geometric_acceptance_reason": deskew_result["geometric_acceptance_reason"],
                    "fallback_attempted": deskew_result["fallback_attempted"],
                    "fallback_succeeded": deskew_result["fallback_succeeded"],
                    "deskew_candidate_rejected_by_ocr": deskew_result["deskew_candidate_rejected_by_ocr"],
                }
                if deskew_result is not None
                else {"enabled": bool(getattr(settings, "fine_deskew_enabled", False))}
            ),
        },
        "header_detection": prepare_detection_result_for_json(detection_result),
        "text_direction_summary": build_text_direction_summary(tokens),
        "table_direction": (detection_result.get("direction_metadata") or {}).get("header_direction"),
        "visual_column_order": (detection_result.get("direction_metadata") or {}).get("visual_column_order_ltr"),
        "row_reconstruction": detection_result.get("row_reconstruction"),
        "row_alignment_summary": (detection_result.get("row_reconstruction") or {}).get("row_alignment_summary"),
        "validation_summary": build_validation_summary(rows, postprocessing_metadata),
        "rows": rows_to_json(rows),
        "postprocessing": postprocessing_metadata,
    }
    full_result["document_quality"] = build_document_quality(full_result)
    full_result["review_queue"] = build_review_queue(full_result)

    if debug_sink is not None:
        debug_sink.update(
            {
                "ocr_input_path": ocr_input_path,
                "original_input_path": original_input_path,
                "layout_image": image,
                "tokens": tokens,
                "detection_result": detection_result,
                "postprocessing_metadata": postprocessing_metadata,
                "final_rows": rows,
                "y_tolerance": settings.y_tolerance,
                "min_match_score": settings.min_match_score,
                "preprocessing_step": full_result.get("preprocessing_step"),
                "preprocessing_used": full_result.get("preprocessing_used"),
            }
        )

    result_json_path = output_dir / "table_rows_result.json"
    result_json_path.write_text(
        json.dumps(full_result, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    print(f"Saved JSON result to: {result_json_path}")

    tokens_path = output_dir / "ocr_tokens.json"
    tokens_path.write_text(
        json.dumps([token_to_dict(t) for t in tokens], ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    print(f"Saved tokens to: {tokens_path}")

    html_path = output_dir / "table_rows_result.html"
    full_result_to_html_table(
        full_result=full_result,
        output_path=html_path,
    )
    print(f"Saved HTML table to: {html_path}")

    if image is not None and getattr(settings, "save_debug_images", False):
        written = generate_annotated_debug_images(
            image=image,
            detection_result=detection_result,
            rows=rows,
            settings=settings,
            output_dir=output_dir,
        )
        for label, path in written.items():
            print(f"Saved {label.replace('_', ' ')} image to: {path}")
    else:
        print("Skipped annotated images because debug image saving is disabled or no OCR raster image is available.")

    print("\nDetected rows preview:")

    for row in rows:
        print(f"\nRow {row.row_id}:")
        for key, value in row.cells.items():
            print(f"  {key}: {value}")

    print("\nDone.")

    return full_result
