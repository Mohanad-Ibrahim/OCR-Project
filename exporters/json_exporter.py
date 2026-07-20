from typing import Any

from core.models import OCRLine, OCRToken, RawTableRow


def reconstructed_test_name(row: RawTableRow) -> str | None:
    validation = row.validation_metadata or {}
    return validation.get("raw_test_name") or (row.cells or {}).get("test_name")


def token_to_dict(token: OCRToken) -> dict[str, Any]:
    result = {
        "text": token.text,
        "bbox": token.bbox,
        "confidence": token.confidence,
        "cx": token.cx,
        "cy": token.cy,
    }
    for key in [
        "page_number",
        "source_type",
        "source_reliability",
        "source_page_width",
        "source_page_height",
        "page_classification",
        "pdf_block_no",
        "pdf_line_no",
        "pdf_word_no",
    ]:
        if hasattr(token, key):
            result[key] = getattr(token, key)
    return result


def line_to_dict(line: OCRLine) -> dict[str, Any]:
    return {
        "line_id": line.line_id,
        "text": line.text,
        "bbox": line.bbox,
        "avg_confidence": line.avg_confidence,
        "cy": line.cy,
        "tokens": [token_to_dict(t) for t in line.tokens],
    }


def prepare_detection_result_for_json(detection_result: dict[str, Any]):
    result = detection_result.copy()
    lines = result.get("lines", [])
    result["lines"] = [line_to_dict(line) for line in lines]
    return result


def rows_to_json(rows: list[RawTableRow]):
    result = []
    for row in rows:
        merge_metadata = row.merge_metadata or {}
        text_direction = merge_metadata.get("text_direction") or {}
        validation = row.validation_metadata or {}
        logical_test_name = reconstructed_test_name(row)
        item = {
            "row_id": row.row_id,
            "line_id": row.line_id,
            "raw_text": row.raw_text,
            "test_name_raw": logical_test_name,
            "test_name": logical_test_name,
            "test_name_normalized": logical_test_name,
            "canonical_name": validation.get("canonical_name"),
            "language": text_direction.get("script"),
            "direction": text_direction.get("direction") or text_direction.get("line_direction"),
            "mixed_script": text_direction.get("mixed_script"),
            "bbox": row.bbox,
            "avg_confidence": row.avg_confidence,
            "cells": row.cells,
            "cell_tokens": row.cell_tokens,
            "merge_metadata": merge_metadata,
            "validation": row.validation_metadata,
        }
        if validation.get("field_confidence") is not None:
            item["field_confidence"] = validation.get("field_confidence")
        if validation.get("row_quality") is not None:
            item["row_quality"] = validation.get("row_quality")
        for key in ["page_number", "source_type", "source_document_type", "page_classification", "page_status"]:
            if key in merge_metadata:
                item[key] = merge_metadata[key]
        result.append(item)
    return result
