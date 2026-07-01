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
