from core.models import RawTableRow
from postprocessing.field_validation import (
    confidence_band,
    field_confidence,
    parse_reference_range,
    parse_result_value,
    validate_unit,
)
from postprocessing.row_postprocessor import postprocess_rows


def make_row(row_id, cells, confidences=None):
    confidences = confidences or {}
    cell_tokens = {}
    for key, value in cells.items():
        if value is None:
            cell_tokens[key] = []
            continue
        cell_tokens[key] = [
            {
                "text": str(value),
                "bbox": [0, 0, 1, 1],
                "confidence": confidences.get(key, 0.99),
                "cx": 0.5,
                "cy": 0.5,
            }
        ]
    return RawTableRow(
        row_id=row_id,
        line_id=row_id,
        raw_text=" ".join(str(value) for value in cells.values() if value),
        bbox=[0, 0, 1, 1],
        avg_confidence=0.99,
        cells=cells,
        cell_tokens=cell_tokens,
    )


def test_result_parser_numeric_forms():
    assert parse_result_value("7510")["parsed"]["value"] == 7510.0
    assert parse_result_value("11.8")["parsed"]["value"] == 11.8
    assert parse_result_value(".5")["warnings"] == ["ambiguous_leading_decimal"]
    assert parse_result_value("-2")["parsed"]["value"] == -2.0
    assert parse_result_value("1,250")["parsed"]["value"] == 1250.0


def test_result_parser_comparator_text_ratio_invalid_and_empty():
    assert parse_result_value("<=10")["parsed"]["comparator"] == "<="
    assert parse_result_value("Positive")["status"] == "valid_text"
    assert parse_result_value("1:2")["parsed"]["kind"] == "ratio"
    assert parse_result_value("SRNN")["warnings"] == ["unparseable_result"]
    assert parse_result_value("")["warnings"] == ["missing_result"]


def test_reference_range_parser_forms():
    assert parse_reference_range("13.5 - 18.0")["parsed"]["kind"] == "interval"
    assert parse_reference_range("13.5 to 18.0")["normalized_text"] == "13.5 - 18.0"
    assert parse_reference_range("13.5–18.0")["normalized_text"] == "13.5 - 18.0"
    assert parse_reference_range("<5")["parsed"]["kind"] == "one_sided"
    assert parse_reference_range("Negative")["status"] == "valid_text"


def test_reference_range_parser_review_cases():
    leading = parse_reference_range(".5-20")
    assert leading["parsed"]["low"] == 0.5
    assert leading["status"] == "needs_review"
    assert "ambiguous_leading_decimal" in leading["warnings"]

    assert "reversed_reference_range" in parse_reference_range("10-5")["warnings"]
    assert "malformed_reference_range" in parse_reference_range("1.54.5")["warnings"]
    assert "malformed_reference_range" in parse_reference_range("-:.")["warnings"]
    assert parse_reference_range("")["status"] == "missing"


def test_unit_validation_forms():
    assert validate_unit("mg/dl")["normalized"] == "mg/dL"
    assert validate_unit("IU/L")["status"] == "valid"
    assert validate_unit("custom/unit")["status"] == "unknown_plausible"
    assert "missing_unit" in validate_unit("")["warnings"]
    assert validate_unit("8")["status"] == "invalid_or_misaligned"
    assert "numeric_only_unit" in validate_unit("8")["warnings"]
    assert "malformed_unit" in validate_unit("-:.")["warnings"]


def test_confidence_bands_and_aggregation():
    assert confidence_band(0.95) == "high"
    assert confidence_band(0.75) == "medium"
    assert confidence_band(0.5) == "low"
    assert confidence_band(0.2) == "critical"
    assert field_confidence([{"confidence": 0.9}, {"confidence": 0.4}]) == 0.4


def test_row_status_accepted_and_with_warnings():
    accepted, _ = postprocess_rows([
        make_row(0, {"test_name": "ALBUMIN", "result_value": "3.8", "unit": "g/dl", "reference_range": "3.5-5.0", "flag": None})
    ])
    assert accepted[0].validation_metadata["review_status"] == "accepted"

    warnings, _ = postprocess_rows([
        make_row(0, {"test_name": "ALBUMIN", "result_value": "3.8", "unit": "custom/unit", "reference_range": "3.5-5.0", "flag": None})
    ])
    assert warnings[0].validation_metadata["review_status"] == "accepted_with_warnings"
    assert "unknown_unit" in warnings[0].validation_metadata["validation_warnings"]


def test_row_status_needs_review_for_low_confidence_malformed_range_and_rejected_non_result():
    low_conf, _ = postprocess_rows([
        make_row(
            0,
            {"test_name": "Hematocrit", "result_value": "62", "unit": "%", "reference_range": "40-50", "flag": None},
            confidences={"result_value": 0.359},
        )
    ])
    assert low_conf[0].validation_metadata["result"]["parsed"]["value"] == 62.0
    assert "critically_low_result_confidence" in low_conf[0].validation_metadata["validation_warnings"]
    assert low_conf[0].validation_metadata["review_status"] == "needs_review"

    malformed, _ = postprocess_rows([
        make_row(0, {"test_name": "Platelets", "result_value": "250", "unit": "x1000/cumm", "reference_range": "1.54.5", "flag": None})
    ])
    assert "malformed_reference_range" in malformed[0].validation_metadata["validation_warnings"]

    _, rejected_meta = postprocess_rows([
        make_row(0, {"test_name": "DIFFERENTIALCOUNT", "result_value": None, "unit": None, "reference_range": None, "flag": None})
    ])
    assert rejected_meta[0]["review_status"] == "rejected"


def test_unknown_structured_row_preserved_with_parsed_fields_and_review_status():
    processed, metadata = postprocess_rows([
        make_row(0, {"test_name": "UNKNOWN BIOMARKER", "result_value": "12.5", "unit": "ng/mL", "reference_range": "5-20", "flag": None})
    ])

    row = processed[0]
    validation = row.validation_metadata
    assert row.cells["test_name"] == "UNKNOWN BIOMARKER"
    assert validation["canonical_name"] is None
    assert validation["test_code"] is None
    assert validation["result"]["parsed"]["value"] == 12.5
    assert validation["reference_range"]["parsed"]["low"] == 5.0
    assert validation["normalization_status"] == "unresolved"
    assert validation["review_status"] == "needs_review"
    assert "unresolved_test_name" in metadata[0]["validation_warnings"]


def test_unknown_row_with_unparseable_result_is_preserved():
    processed, _ = postprocess_rows([
        make_row(0, {"test_name": "NEW TEST", "result_value": "SRNN", "unit": "IU/L", "reference_range": "2-8", "flag": None})
    ])

    validation = processed[0].validation_metadata
    assert processed[0].cells["result_value"] == "SRNN"
    assert validation["result"]["status"] == "invalid"
    assert validation["unit"]["raw"] == "IU/L"
    assert validation["reference_range"]["raw"] == "2-8"
    assert validation["review_status"] == "needs_review"


def test_invalid_alphabetic_result_with_critical_confidence_emits_parse_and_confidence_warnings():
    parsed = parse_result_value("SRNN", confidence=0.3698)

    assert parsed["raw"] == "SRNN"
    assert parsed["parsed"] is None
    assert parsed["status"] == "invalid"
    assert parsed["warnings"] == ["unparseable_result", "critically_low_result_confidence"]


def test_invalid_result_confidence_warning_by_threshold():
    assert parse_result_value("SRNN", confidence=0.5)["warnings"] == ["unparseable_result", "low_result_confidence"]
    assert parse_result_value("SRNN", confidence=0.95)["warnings"] == ["unparseable_result"]


def test_textual_result_with_low_confidence_receives_confidence_warning():
    parsed = parse_result_value("Positive", confidence=0.5)

    assert parsed["status"] == "needs_review"
    assert parsed["warnings"] == ["low_result_confidence"]


def test_missing_result_without_evidence_does_not_receive_confidence_warning():
    parsed = parse_result_value(None, confidence=None)

    assert parsed["warnings"] == ["missing_result"]
    assert "low_result_confidence" not in parsed["warnings"]
    assert "critically_low_result_confidence" not in parsed["warnings"]


def test_invalid_result_warning_codes_are_not_duplicated_and_row_remains_review():
    processed, metadata = postprocess_rows([
        make_row(
            0,
            {"test_name": "NEW TEST", "result_value": "SRNN", "unit": "IU/L", "reference_range": "2-8", "flag": None},
            confidences={"result_value": 0.3698},
        )
    ])

    warnings = processed[0].validation_metadata["result"]["warnings"]
    assert warnings == ["unparseable_result", "critically_low_result_confidence"]
    assert len(warnings) == len(set(warnings))
    assert processed[0].validation_metadata["review_status"] == "needs_review"
    assert "unparseable_result" in metadata[0]["validation_warnings"]
    assert "critically_low_result_confidence" in metadata[0]["validation_warnings"]
