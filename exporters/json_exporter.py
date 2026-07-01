from typing import Any

from core.models import OCRLine, OCRToken, RawTableRow


def token_to_dict(token: OCRToken) -> dict[str, Any]:
    return {
        "text": token.text,
        "bbox": token.bbox,
        "confidence": token.confidence,
        "cx": token.cx,
        "cy": token.cy,
    }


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
    return [
        {
            "row_id": row.row_id,
            "line_id": row.line_id,
            "raw_text": row.raw_text,
            "bbox": row.bbox,
            "avg_confidence": row.avg_confidence,
            "cells": row.cells,
            "cell_tokens": row.cell_tokens,
        }
        for row in rows
    ]
