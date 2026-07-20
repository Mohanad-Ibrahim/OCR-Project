import json

from core.models import OCRLine, OCRToken, RawTableRow
from exporters.html_exporter import full_result_to_html_table
from exporters.json_exporter import rows_to_json
from layout.header_detector import detect_header_columns
from layout.row_builder import build_line_candidate, build_table_rows
from layout.text_direction import (
    classify_text_script,
    dominant_direction,
    logical_text,
    normalize_arabic_digits,
    normalize_arabic_punctuation_spacing,
)
from postprocessing.field_validation import parse_reference_range, parse_result_value, validate_unit
from postprocessing.field_validation import validate_flag
from postprocessing.normalizers import normalize_lab_test_name, normalize_result_value, normalize_unit
from postprocessing.row_postprocessor import postprocess_rows
from postprocessing.row_roles import classify_row_role
from pipeline import build_text_direction_summary


def token(text, x1, y1, x2, y2, confidence=0.94):
    return OCRToken(
        text=text,
        bbox=[x1, y1, x2, y2],
        confidence=confidence,
        cx=(x1 + x2) / 2,
        cy=(y1 + y2) / 2,
    )


def line(line_id, parts):
    tokens = [token(*part) for part in parts]
    return OCRLine(
        line_id=line_id,
        text=" ".join(item.text for item in tokens),
        tokens=tokens,
        bbox=[
            min(item.bbox[0] for item in tokens),
            min(item.bbox[1] for item in tokens),
            max(item.bbox[2] for item in tokens),
            max(item.bbox[3] for item in tokens),
        ],
        avg_confidence=sum(item.confidence for item in tokens) / len(tokens),
        cy=sum(item.cy for item in tokens) / len(tokens),
    )


def rtl_columns():
    return {
        "flag": {"x_center": 50, "x_min_estimated": 0, "x_max_estimated": 100},
        "unit": {"x_center": 150, "x_min_estimated": 100, "x_max_estimated": 220},
        "reference_range": {"x_center": 300, "x_min_estimated": 220, "x_max_estimated": 380},
        "result_value": {"x_center": 460, "x_min_estimated": 380, "x_max_estimated": 540},
        "test_name": {"x_center": 650, "x_min_estimated": 540, "x_max_estimated": None},
    }


def arabic_header_tokens():
    return [
        token("الحالة", 25, 10, 75, 28),
        token("الوحدة", 120, 10, 180, 28),
        token("المدى", 270, 10, 330, 28),
        token("النتيجة", 425, 10, 495, 28),
        token("الفحص", 620, 10, 680, 28),
    ]


def test_script_classification_and_direction():
    assert classify_text_script("الهيموغلوبين") == "arabic"
    assert classify_text_script("HbA1c") == "latin"
    assert classify_text_script("HbA1c السكر") == "mixed"
    assert classify_text_script("۱۲.۵") == "numeric"
    assert dominant_direction("الهيموغلوبين") == "rtl"
    assert dominant_direction("Hemoglobin") == "ltr"


def test_arabic_and_persian_digits_normalize_for_parsing_only():
    assert normalize_arabic_digits("١٢٫٥") == "12.5"
    assert normalize_arabic_digits("۱۲٫۵") == "12.5"
    parsed = parse_result_value("١٢٫٥")
    assert parsed["raw"] == "١٢٫٥"
    assert parsed["normalized_text"] == "12.5"
    assert parsed["parsed"]["value"] == 12.5


def test_punctuation_spacing_normalization_is_conservative():
    assert normalize_arabic_punctuation_spacing("نتيجة ، عالية") == "نتيجة, عالية"


def test_rtl_logical_order_never_reverses_token_characters():
    tokens = [
        token("البيضاء", 560, 10, 620, 28),
        token("WBC", 625, 10, 665, 28),
        token("كريات", 690, 10, 750, 28),
    ]

    assert logical_text(tokens) == "كريات WBC البيضاء"


def test_arabic_header_detection_supports_rightmost_test_name():
    result = detect_header_columns(arabic_header_tokens(), y_tolerance=18, min_score=0.78)

    assert result["found"] is True
    assert result["columns"]["test_name"]["x_center"] > result["columns"]["result_value"]["x_center"]
    assert result["direction_metadata"]["header_direction"] == "rtl"
    assert result["direction_metadata"]["visual_column_order_rtl"][0] == "test_name"


def test_arabic_and_bilingual_header_aliases_map_once():
    result = detect_header_columns(
        [
            token("الحالة", 25, 10, 75, 28),
            token("الوحدات Unit", 110, 10, 210, 28),
            token("المعدل الطبيعي Reference Range", 240, 10, 380, 28),
            token("النتيجة Result", 420, 10, 520, 28),
            token("اسم الفحص Test Name", 600, 10, 760, 28),
        ],
        y_tolerance=18,
        min_score=0.78,
    )

    assert result["found"] is True
    assert set(result["columns"]) == {"flag", "unit", "reference_range", "result_value", "test_name"}


def test_ordinary_arabic_medical_row_is_not_header():
    result = detect_header_columns(
        [
            token("١٢", 420, 10, 460, 28),
            token("الهيموغلوبين", 600, 10, 760, 28),
        ],
        y_tolerance=18,
        min_score=0.78,
    )

    assert result["found"] is False


def test_rtl_row_builder_assigns_semantic_columns_by_header_bounds():
    row = line(
        1,
        [
            ("٪", 130, 40, 170, 58),
            ("٤-١٠", 275, 40, 325, 58),
            ("٧٫٥", 435, 40, 485, 58),
            ("البيضاء", 560, 40, 620, 58),
            ("الدم", 630, 40, 675, 58),
            ("كريات", 690, 40, 750, 58),
        ],
    )

    candidate = build_line_candidate(row, rtl_columns())

    assert candidate.cells["test_name"] == "كريات الدم البيضاء"
    assert candidate.cells["result_value"] == "٧٫٥"
    assert candidate.cells["reference_range"] == "٤-١٠"
    assert candidate.cells["unit"] == "٪"
    assert candidate.merge_metadata["text_direction"]["line_direction"] == "rtl"


def test_rtl_table_rows_preserve_manifest_geometry_and_parse_after_postprocess():
    detection = {
        "found": True,
        "columns": rtl_columns(),
        "header_line": {"line_id": 0, "cy": 20, "text": "الفحص النتيجة المدى الوحدة", "bbox": [0, 10, 750, 30]},
        "lines": [
            line(0, [("الفحص", 620, 10, 680, 28), ("النتيجة", 425, 10, 495, 28)]),
            line(
                1,
                [
                    ("٪", 130, 40, 170, 58),
                    ("٤-١٠", 275, 40, 325, 58),
                    ("٧٫٥", 435, 40, 485, 58),
                    ("البيضاء", 560, 40, 620, 58),
                    ("الدم", 630, 40, 675, 58),
                    ("كريات", 690, 40, 750, 58),
                ],
            ),
        ],
    }

    rows = build_table_rows(detection)
    processed, _ = postprocess_rows(rows)

    assert rows[0].cells["test_name"] == "كريات الدم البيضاء"
    assert processed[0].cells["test_name"] == "White Blood Cells / Leukocytes"
    assert processed[0].validation_metadata["result"]["parsed"]["value"] == 7.5
    assert processed[0].validation_metadata["reference_range"]["parsed"]["low"] == 4.0
    assert processed[0].validation_metadata["unit"]["normalized"] == "%"


def test_arabic_multiline_test_name_continuation_merges_logically():
    detection = {
        "found": True,
        "columns": rtl_columns(),
        "header_line": {"line_id": 0, "cy": 20, "text": "الفحص النتيجة", "bbox": [0, 10, 750, 30]},
        "lines": [
            line(0, [("الفحص", 620, 10, 680, 28), ("النتيجة", 425, 10, 495, 28)]),
            line(1, [("١٠", 435, 40, 485, 58), ("متوسط", 690, 40, 750, 58)]),
            line(2, [("الكرية", 560, 62, 620, 80), ("حجم", 630, 62, 675, 80)]),
        ],
    }

    rows = build_table_rows(detection)

    assert rows[0].cells["test_name"] == "متوسط حجم الكرية"
    assert rows[0].merge_metadata["was_merged"] is True


def test_arabic_registry_aliases_resolve_cbc_and_diabetes():
    assert normalize_lab_test_name("الهيموغلوبين")[0] == "Hemoglobin"
    assert normalize_lab_test_name("تعداد كريات الدم الحمراء")[0] == "Red Blood Cells"
    assert normalize_lab_test_name("عدد الصفائح الدموية")[0] == "Platelets"
    assert normalize_lab_test_name("متوسط تركيز هيموغلوبين الكرية MCHC")[0] == "Mean Corpuscular Hemoglobin Concentration"
    assert normalize_lab_test_name("نسبة الوحيدات")[0] == "Monocytes Percentage"
    assert normalize_lab_test_name("نسبة الحمضات")[0] == "Eosinophils Percentage"
    assert normalize_lab_test_name("نسبة القعدات")[0] == "Basophils Percentage"
    assert normalize_lab_test_name("سكر الدم الصائم")[0] == "Fasting Blood Sugar"
    assert normalize_lab_test_name("سكر الدم بعد الطعام")[0] == "Postprandial Blood Sugar"
    assert normalize_lab_test_name("السكر التراكمي")[0] == "Glycated Hemoglobin"
    assert normalize_lab_test_name("متوسط السكر التقديري")[0] == "Estimated Average Glucose"
    assert normalize_lab_test_name("الإنسولين الصائم")[0] == "Fasting Insulin"
    assert normalize_lab_test_name("الببتيد سي")[0] == "C-Peptide"


def test_arabic_units_and_ranges_validate():
    assert normalize_unit("ملغ/دل")[0] == "mg/dL"
    assert validate_unit("غ/دل")["normalized"] == "g/dL"
    assert parse_reference_range("٤ إلى ١٠")["parsed"] == {
        "kind": "interval",
        "low": 4.0,
        "high": 10.0,
        "low_inclusive": True,
        "high_inclusive": True,
    }
    assert parse_reference_range("من ٤ إلى ١٠")["parsed"]["high"] == 10.0
    assert parse_reference_range("أقل من ٥")["parsed"]["comparator"] == "<"
    assert parse_reference_range("≥ ٦")["parsed"]["comparator"] == ">="


def test_arabic_flags_validate_without_clinical_inference():
    assert validate_flag("مرتفع")["normalized"] == "high"
    assert validate_flag("منخفض")["normalized"] == "low"
    assert validate_flag("طبيعي")["normalized"] == "normal"
    assert validate_flag("غير واضح")["status"] == "needs_review"


def test_arabic_textual_results_receive_confidence_warnings():
    parsed = parse_result_value("إيجابي", confidence=0.5)

    assert parsed["parsed"]["value"] == "Positive"
    assert parsed["warnings"] == ["low_result_confidence"]


def test_unrecognized_arabic_result_is_invalid_with_low_confidence_warning():
    parsed = parse_result_value("نص غير معروف", confidence=0.35)

    assert parsed["status"] == "invalid"
    assert parsed["warnings"] == ["unparseable_result", "critically_low_result_confidence"]


def test_arabic_structural_rows_are_rejected():
    role, warnings = classify_row_role(test_name="تعداد الدم الكامل", result_value=None, raw_text="تعداد الدم الكامل")

    assert role == "section_heading"
    assert warnings == ["known section heading"]


def test_arabic_metadata_and_comment_rows_are_rejected():
    assert classify_row_role(test_name="اسم المريض", result_value=None, raw_text="اسم المريض") [0] == "comment"
    assert classify_row_role(test_name="ملاحظات", result_value=None, raw_text="ملاحظات") [0] == "comment"


def test_json_export_includes_direction_metadata_without_altering_cells():
    row = RawTableRow(
        row_id=0,
        line_id=1,
        raw_text="كريات الدم البيضاء ٧٫٥",
        bbox=[0, 0, 1, 1],
        avg_confidence=0.95,
        cells={"test_name": "كريات الدم البيضاء", "result_value": "٧٫٥"},
        cell_tokens={},
        merge_metadata={"text_direction": {"script": "arabic", "direction": "rtl", "mixed_script": False}},
    )

    data = rows_to_json([row])[0]

    assert data["language"] == "arabic"
    assert data["direction"] == "rtl"
    assert data["cells"]["result_value"] == "٧٫٥"


def test_json_preserves_arabic_user_facing_name_alongside_canonical_name():
    row = RawTableRow(
        row_id=0,
        line_id=1,
        raw_text="سكر الدم الصائم ١٠٥",
        bbox=[0, 0, 1, 1],
        avg_confidence=0.95,
        cells={"test_name": "Fasting Blood Sugar", "result_value": "105"},
        cell_tokens={},
        merge_metadata={"text_direction": {"script": "arabic", "direction": "rtl", "mixed_script": False}},
        validation_metadata={"raw_test_name": "سكر الدم الصائم", "canonical_name": "Fasting Blood Sugar"},
    )

    data = rows_to_json([row])[0]

    assert data["test_name"] == "سكر الدم الصائم"
    assert data["test_name_raw"] == "سكر الدم الصائم"
    assert data["canonical_name"] == "Fasting Blood Sugar"
    assert data["cells"]["test_name"] == "Fasting Blood Sugar"


def test_html_export_uses_utf8_and_direction_attributes(tmp_path):
    output = tmp_path / "table.html"
    full_result_to_html_table(
        {
            "input_path": "fixture.png",
            "rows": [
                {
                    "row_id": 0,
                    "direction": "rtl",
                    "raw_text": "كريات الدم البيضاء ٧٫٥",
                    "cells": {"test_name": "كريات الدم البيضاء", "result_value": "٧٫٥", "unit": "٪", "reference_range": "٤-١٠", "flag": None},
                    "validation": {"result": {"raw": "٧٫٥", "parsed": {"value": 7.5}, "status": "valid"}},
                }
            ],
        },
        output,
    )

    html = output.read_text(encoding="utf-8")
    assert '<meta charset="UTF-8">' in html
    assert 'dir="rtl"' in html
    assert "كريات الدم البيضاء" in html


def test_document_level_text_direction_summary_counts_scripts():
    summary = build_text_direction_summary([
        token("الهيموغلوبين", 0, 0, 10, 10),
        token("HbA1c", 20, 0, 40, 10),
        token("۱۲٫۵", 50, 0, 70, 10),
        token("السكر HbA1c", 80, 0, 130, 10),
    ])

    assert summary["document_direction"] == "rtl"
    assert summary["arabic_token_count"] == 1
    assert summary["latin_token_count"] == 1
    assert summary["numeric_token_count"] == 1
    assert summary["mixed_token_count"] == 1


def test_normalize_result_value_accepts_persian_digits():
    normalized, meta = normalize_result_value("۱۲٫۵")

    assert normalized == "12.5"
    assert meta["type"] == "numeric"


def test_warning_codes_not_duplicated_for_arabic_invalid_result_row():
    row = RawTableRow(
        row_id=0,
        line_id=0,
        raw_text="اختبار نص غير معروف",
        bbox=[0, 0, 1, 1],
        avg_confidence=0.99,
        cells={"test_name": "اختبار جديد", "result_value": "نص غير معروف", "unit": "ملغ/دل", "reference_range": "١-٢", "flag": None},
        cell_tokens={
            "test_name": [],
            "result_value": [{"text": "نص غير معروف", "bbox": [0, 0, 1, 1], "confidence": 0.35, "cx": 0.5, "cy": 0.5}],
            "unit": [],
            "reference_range": [],
            "flag": [],
        },
    )

    processed, _ = postprocess_rows([row])
    warnings = processed[0].validation_metadata["result"]["warnings"]

    assert warnings == ["unparseable_result", "critically_low_result_confidence"]
    assert len(warnings) == len(set(warnings))
    assert processed[0].validation_metadata["review_status"] == "needs_review"
