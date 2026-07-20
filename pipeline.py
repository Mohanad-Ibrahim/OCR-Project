import json
from pathlib import Path
from time import perf_counter
from typing import Any

from config.settings import AppSettings
from adaptive_preprocessing import public_candidate_report, run_adaptive_preprocessing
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


def process_tokens_to_rows(tokens: list[Any], settings: AppSettings) -> tuple[dict[str, Any], list[Any], list[dict[str, Any]]]:
    detection_result = detect_header_columns(
        tokens=tokens,
        y_tolerance=settings.y_tolerance,
        min_score=settings.min_match_score,
    )
    rows = build_table_rows(detection_result)
    rows, postprocessing_metadata = postprocess_rows(rows)
    rows = annotate_rows_with_quality(rows)
    return detection_result, rows, postprocessing_metadata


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


def run_pdf_pipeline(settings: AppSettings, ocr=None) -> dict[str, Any]:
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
                    page_tokens, render_diagnostics = render_and_ocr_page(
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

                detection_result, rows, postprocessing_metadata = process_tokens_to_rows(page_tokens, settings)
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


def run_pipeline(settings: AppSettings, ocr=None) -> dict[str, Any]:
    output_dir = Path(settings.output_dir)
    output_dir.mkdir(parents=True, exist_ok=True)

    original_input_path = settings.image_path

    file_type = detect_file_type(settings.image_path)
    if file_type == "pdf":
        return run_pdf_pipeline(settings, ocr=ocr)
    is_image = file_type == "image"

    image = None
    adaptive_report = None
    adaptive_report_path = None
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
            generated_working_images.append(preprocessed_path)
            print(f"OCR will use preprocessed image: {ocr_input_path}")

        else:
            print("Preprocessing disabled. OCR will use original image.")

        if getattr(settings, "save_debug_images", False):
            print("Reading OCR image for debug annotation...")
            image = read_image(ocr_input_path)

    else:
        print(f"Input is {file_type}. Skipping image preprocessing and annotation drawing.")

    if adaptive_report is None:
        print("Loading document as tokens...")
        tokens = load_document_as_tokens(
            file_path=ocr_input_path,
            settings=settings,
            ocr=ocr,
        )

        if not tokens:
            raise RuntimeError("No tokens extracted from input file.")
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
        rows = build_table_rows(detection_result)

        print(f"Rows found: {len(rows)}")

        print("Postprocessing rows...")
        rows, postprocessing_metadata = postprocess_rows(rows)
        rows = annotate_rows_with_quality(rows)
        print("Postprocessing finished.")
    else:
        print(f"Tokens found: {len(tokens)}")
        print(f"Rows found: {len(rows)}")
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

    if is_image and image is not None and getattr(settings, "save_debug_images", False):
        annotated_columns = draw_detected_columns(
            image,
            detection_result,
            draw_column_bounds=settings.draw_column_bounds,
        )
        annotated_columns_path = output_dir / "annotated_columns.png"
        save_image(annotated_columns_path, annotated_columns)
        print(f"Saved annotated columns image to: {annotated_columns_path}")

        annotated_rows = draw_table_rows(image, rows)
        annotated_rows_path = output_dir / "annotated_rows.png"
        save_image(annotated_rows_path, annotated_rows)
        print(f"Saved annotated rows image to: {annotated_rows_path}")

        annotated_all = draw_columns_and_rows(
            image,
            detection_result,
            rows,
            draw_column_bounds=settings.draw_column_bounds,
            draw_row_boxes=settings.draw_row_boxes,
        )
        annotated_all_path = output_dir / "annotated_columns_and_rows.png"
        save_image(annotated_all_path, annotated_all)
        print(f"Saved combined annotated image to: {annotated_all_path}")

    else:
        print("Skipped annotated images because debug image saving is disabled or input file is not an image.")

    print("\nDetected rows preview:")

    for row in rows:
        print(f"\nRow {row.row_id}:")
        for key, value in row.cells.items():
            print(f"  {key}: {value}")

    print("\nDone.")

    return full_result
