from typing import Any

from core.models import OCRLine, OCRToken, RawTableRow
from utils.text import normalize_text
from postprocessing.cell_classifier import classify_cell_text, is_text_compatible_with_column

def assign_token_to_column(token: OCRToken, columns: dict[str, Any]) -> str | None:
    if not columns:
        return None

    for column_key, col in columns.items():
        x_min = col.get("x_min_estimated")
        x_max = col.get("x_max_estimated")

        if x_min is None:
            continue

        if x_max is None:
            if token.cx >= x_min:
                return column_key
        else:
            if x_min <= token.cx < x_max:
                return column_key

    nearest_key = None
    nearest_distance = None

    for column_key, col in columns.items():
        distance = abs(token.cx - col["x_center"])
        if nearest_distance is None or distance < nearest_distance:
            nearest_distance = distance
            nearest_key = column_key

    return nearest_key


def is_noise_or_footer_line(text: str) -> bool:
    normalized = normalize_text(text)

    bad_phrases = [
        "end of report",
        "endofreport",
        "test report",
        "patient",
        "referred dr",
        "reported dt",
        "collection dt",
        "***",
        "*****",
    ]

    for phrase in bad_phrases:
        if phrase in normalized:
            return True

    return False


def build_row_from_line(row_id: int, line: OCRLine, columns: dict[str, Any]) -> RawTableRow:
    cells: dict[str, list[str]] = {column_key: [] for column_key in columns.keys()}
    cell_tokens: dict[str, list[dict[str, Any]]] = {column_key: [] for column_key in columns.keys()}

    for token in line.tokens:
        column_key = assign_token_to_column(token, columns)

        if column_key is None:
            continue

        cells[column_key].append(token.text)
        cell_tokens[column_key].append(
            {
                "text": token.text,
                "bbox": token.bbox,
                "confidence": token.confidence,
                "cx": token.cx,
                "cy": token.cy,
            }
        )

    final_cells: dict[str, str | None] = {}

    for column_key, parts in cells.items():
        text = " ".join(parts).strip()
        final_cells[column_key] = text if text else None

    return RawTableRow(
        row_id=row_id,
        line_id=line.line_id,
        raw_text=line.text,
        bbox=line.bbox,
        avg_confidence=line.avg_confidence,
        cells=final_cells,
        cell_tokens=cell_tokens,
    )


def is_valid_table_row(row: RawTableRow) -> bool:
    if is_noise_or_footer_line(row.raw_text):
        return False

    test_name = row.cells.get("test_name")
    result_value = row.cells.get("result_value")
    reference_range = row.cells.get("reference_range")
    unit = row.cells.get("unit")
    flag = row.cells.get("flag")

    if not test_name:
        return False

    if result_value or reference_range or unit or flag:
        return True

    return False


def build_table_rows(detection_result: dict[str, Any]) -> list[RawTableRow]:
    if not detection_result["found"]:
        return []

    columns = detection_result["columns"]
    lines: list[OCRLine] = detection_result["lines"]

    header_line_id = detection_result["header_line"]["line_id"]
    header_cy = detection_result["header_line"]["cy"]

    rows: list[RawTableRow] = []
    row_id = 0

    for line in lines:
        if line.line_id == header_line_id:
            continue

        if line.cy <= header_cy:
            continue

        candidate = build_row_from_line(row_id=row_id, line=line, columns=columns)

        if is_valid_table_row(candidate):
            rows.append(candidate)
            row_id += 1

    return rows
