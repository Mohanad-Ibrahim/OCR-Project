from dataclasses import replace, asdict
from typing import Any

from core.models import RawTableRow
from postprocessing.dictionaries import UNIT_DICTIONARY
from postprocessing.normalizers import (
    normalize_flag,
    normalize_lab_test_name,
    normalize_reference_range,
    normalize_result_value,
    normalize_unit,
)
from postprocessing.validators import (
    is_valid_flag,
    is_valid_reference_range,
    is_valid_result_value,
    is_valid_unit,
)


VALID_UNITS = set(UNIT_DICTIONARY.keys())


def postprocess_row(row: RawTableRow) -> tuple[RawTableRow, dict[str, Any]]:
    original_cells = dict(row.cells)
    cells = dict(row.cells)

    metadata = {
        "row_id": row.row_id,
        "corrections": {},
        "validation": {},
        "warnings": [],
        "original_cells": original_cells,
    }

    # Normalize test name
    normalized_test_name, test_meta = normalize_lab_test_name(cells.get("test_name"))
    cells["test_name"] = normalized_test_name
    metadata["corrections"]["test_name"] = test_meta

    # Normalize result value
    normalized_result, result_meta = normalize_result_value(cells.get("result_value"))
    cells["result_value"] = normalized_result
    metadata["corrections"]["result_value"] = result_meta

    # If result had a flag attached like 12.5H and flag column is empty
    extracted_flag = result_meta.get("flag")
    if extracted_flag and not cells.get("flag"):
        cells["flag"] = extracted_flag
        metadata["warnings"].append("Flag was extracted from result_value.")

    # Normalize unit
    normalized_unit, unit_meta = normalize_unit(cells.get("unit"))
    cells["unit"] = normalized_unit
    metadata["corrections"]["unit"] = unit_meta

    # Normalize reference range
    normalized_range, range_meta = normalize_reference_range(cells.get("reference_range"))
    cells["reference_range"] = normalized_range
    metadata["corrections"]["reference_range"] = range_meta

    # Normalize flag
    normalized_flag, flag_meta = normalize_flag(cells.get("flag"))
    cells["flag"] = normalized_flag
    metadata["corrections"]["flag"] = flag_meta

    # Validation
    metadata["validation"]["result_value"] = is_valid_result_value(cells.get("result_value"))
    metadata["validation"]["unit"] = is_valid_unit(cells.get("unit"), VALID_UNITS)
    metadata["validation"]["reference_range"] = is_valid_reference_range(cells.get("reference_range"))
    metadata["validation"]["flag"] = is_valid_flag(cells.get("flag"))

    if not metadata["validation"]["result_value"]:
        metadata["warnings"].append("Invalid or suspicious result_value.")

    if not metadata["validation"]["unit"]:
        metadata["warnings"].append("Invalid or unknown unit.")

    if not metadata["validation"]["reference_range"]:
        metadata["warnings"].append("Invalid or suspicious reference_range.")

    if not metadata["validation"]["flag"]:
        metadata["warnings"].append("Invalid flag.")

    new_row = replace(row, cells=cells)

    return new_row, metadata


def postprocess_rows(rows: list[RawTableRow]) -> tuple[list[RawTableRow], list[dict[str, Any]]]:
    processed_rows = []
    metadata = []

    for row in rows:
        processed_row, row_meta = postprocess_row(row)
        processed_rows.append(processed_row)
        metadata.append(row_meta)

    return processed_rows, metadata