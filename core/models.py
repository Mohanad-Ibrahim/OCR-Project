from dataclasses import dataclass
from typing import Any


@dataclass
class OCRToken:
    text: str
    bbox: list[int]
    confidence: float | None
    cx: float
    cy: float


@dataclass
class OCRLine:
    line_id: int
    text: str
    tokens: list[OCRToken]
    bbox: list[int]
    avg_confidence: float | None
    cy: float


@dataclass
class ColumnMatch:
    column_key: str
    matched_text: str
    matched_alias: str
    score: float
    x_center: float
    bbox: list[int]
    header_line_id: int


@dataclass
class RawTableRow:
    row_id: int
    line_id: int
    raw_text: str
    bbox: list[int]
    avg_confidence: float | None
    cells: dict[str, str | None]
    cell_tokens: dict[str, list[dict[str, Any]]]
    merge_metadata: dict[str, Any] | None = None
    validation_metadata: dict[str, Any] | None = None


@dataclass
class TableLineCandidate:
    line_index: int
    page_index: int | None
    table_index: int | None
    raw_text: str
    test_name_raw: str | None
    result_value_raw: str | None
    reference_range_raw: str | None
    unit_raw: str | None
    flag_raw: str | None
    bounding_box: list[int]
    y_top: float
    y_bottom: float
    y_center: float
    confidence: float | None
    source_token_indices: list[int]
    cells: dict[str, str | None]
    cell_tokens: dict[str, list[dict[str, Any]]]
    row_role: str
    candidate_kind: str
    merge_metadata: dict[str, Any]
