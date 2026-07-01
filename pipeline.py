import json
from pathlib import Path
from typing import Any

from config.settings import AppSettings
from exporters.json_exporter import (
    prepare_detection_result_for_json,
    rows_to_json,
    token_to_dict,
)
from exporters.html_exporter import full_result_to_html_table
from input.document_loader import load_document_as_tokens
from input.file_detector import detect_file_type
from io_utils.image_io import read_image, save_image
from layout.header_detector import detect_header_columns
from layout.row_builder import build_table_rows
from preprocessing import preprocess_document
from visualization.drawer import (
    draw_columns_and_rows,
    draw_detected_columns,
    draw_table_rows,
)
from postprocessing.row_postprocessor import postprocess_rows


def run_pipeline(settings: AppSettings, ocr=None) -> dict[str, Any]:
    output_dir = Path(settings.output_dir)
    output_dir.mkdir(parents=True, exist_ok=True)

    original_input_path = settings.image_path

    file_type = detect_file_type(settings.image_path)
    is_image = file_type == "image"

    image = None

    # المسار الذي سيستخدمه OCR فعلياً
    # بالبداية يكون نفس الملف الأصلي
    ocr_input_path = settings.image_path

    if is_image:
        print("Input is image.")

        if settings.use_preprocessing:
            print("Running preprocessing before OCR...")

            preprocessing_dir = output_dir / "preprocessing_steps"

            preprocessed_path = preprocess_document(
                image_path=settings.image_path,
                output_dir=preprocessing_dir,
                return_step=settings.preprocessing_step,
            )

            ocr_input_path = str(preprocessed_path)
            print(f"OCR will use preprocessed image: {ocr_input_path}")

        else:
            print("Preprocessing disabled. OCR will use original image.")

        print("Reading OCR image for annotation...")
        image = read_image(ocr_input_path)

    else:
        print(f"Input is {file_type}. Skipping image preprocessing and annotation drawing.")

    print("Loading document as tokens...")
    tokens = load_document_as_tokens(
        file_path=ocr_input_path,
        settings=settings,
        ocr=ocr,
    )

    if not tokens:
        raise RuntimeError("No tokens extracted from input file.")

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
    print("Postprocessing finished.")

    full_result = {
        "input_path": original_input_path,
        "ocr_input_path": ocr_input_path,
        "input_type": file_type,
        "preprocessing_used": bool(is_image and settings.use_preprocessing),
        "preprocessing_step": settings.preprocessing_step if is_image and settings.use_preprocessing else None,
        "header_detection": prepare_detection_result_for_json(detection_result),
        "rows": rows_to_json(rows),
        "postprocessing": postprocessing_metadata,
    }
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

    if is_image and image is not None:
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
        print("Skipped annotated images because input file is not an image.")

    print("\nDetected rows preview:")

    for row in rows:
        print(f"\nRow {row.row_id}:")
        for key, value in row.cells.items():
            print(f"  {key}: {value}")

    print("\nDone.")

    return full_result