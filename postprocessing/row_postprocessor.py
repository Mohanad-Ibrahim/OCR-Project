from dataclasses import replace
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
from postprocessing.field_validation import validate_row_fields
from postprocessing.row_roles import classify_row_role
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
        "merge_metadata": row.merge_metadata,
    }

    row_role, role_warnings = classify_row_role(
        test_name=cells.get("test_name"),
        result_value=cells.get("result_value"),
        raw_text=row.raw_text,
        avg_confidence=row.avg_confidence,
    )
    metadata["row_role"] = row_role
    metadata["row_role_warnings"] = role_warnings
    metadata["rejected"] = row_role in {"section_heading", "comment", "narrative", "footer", "noise"}
    metadata["warnings"].extend(role_warnings)

    # Normalize test name
    normalized_test_name, test_meta = normalize_lab_test_name(
        cells.get("test_name"),
        unit_text=cells.get("unit"),
        confidence=row.avg_confidence,
    )
    cells["test_name"] = normalized_test_name
    metadata["corrections"]["test_name"] = test_meta
    unresolved_test_name = test_meta.get("normalization_status") == "unresolved"

    # Normalize result value
    normalized_result, result_meta = normalize_result_value(cells.get("result_value"))
    cells["result_value"] = normalized_result
    metadata["corrections"]["result_value"] = result_meta

    # If result had a flag attached like 12.5H and flag column is empty
    extracted_flag = result_meta.get("flag")
    if extracted_flag and not cells.get("flag"):
        cells["flag"] = extracted_flag
        metadata["warnings"].append("Flag was extracted from result_value.")

    # Preserve structured fields for registry-unresolved rows; OCR-004.1 only requires name resolution safety.
    if unresolved_test_name:
        normalized_unit, unit_meta = cells.get("unit"), {
            "changed": False,
            "score": 0.0,
            "matched_alias": None,
            "skipped": True,
            "reason": "unresolved_test_name_preserve_raw_unit",
        }
    else:
        normalized_unit, unit_meta = normalize_unit(cells.get("unit"))
    cells["unit"] = normalized_unit
    metadata["corrections"]["unit"] = unit_meta

    # Normalize reference range
    if unresolved_test_name:
        normalized_range, range_meta = cells.get("reference_range"), {
            "type": "unparsed_for_unresolved_test_name",
            "changed": False,
            "skipped": True,
            "reason": "unresolved_test_name_preserve_raw_reference_range",
        }
    else:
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

    validation_metadata = validate_row_fields(
        original_cells=original_cells,
        normalized_cells=cells,
        cell_tokens=row.cell_tokens,
        test_meta=test_meta,
        row_role=row_role,
        rejected=metadata["rejected"],
        merge_metadata=row.merge_metadata,
    )
    metadata["field_validation"] = validation_metadata
    metadata["review_status"] = validation_metadata["review_status"]
    metadata["validation_warnings"] = validation_metadata["validation_warnings"]
    metadata["warnings"].extend(
        warning for warning in validation_metadata["validation_warnings"] if warning not in metadata["warnings"]
    )

    new_row = replace(row, cells=cells, validation_metadata=validation_metadata)

    return new_row, metadata


def postprocess_rows(rows: list[RawTableRow]) -> tuple[list[RawTableRow], list[dict[str, Any]]]:
    processed_rows = []
    metadata = []

    for row in rows:
        processed_row, row_meta = postprocess_row(row)
        metadata.append(row_meta)
        if row_meta.get("rejected"):
            continue
        processed_rows.append(processed_row)

    return processed_rows, metadata
