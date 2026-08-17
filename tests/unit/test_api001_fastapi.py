import json
import sys
from pathlib import Path

ENV311_SITE_PACKAGES = Path.home() / ".conda" / "envs" / "env311" / "Lib" / "site-packages"
if ENV311_SITE_PACKAGES.exists() and str(ENV311_SITE_PACKAGES) not in sys.path:
    sys.path.insert(0, str(ENV311_SITE_PACKAGES))

import pytest
import cv2
import numpy as np
from fastapi.testclient import TestClient

from api.config import APISettings
from api.dependencies import get_settings
from api.errors import APIError
from api.app import app
from api.middleware import safe_request_id
from api.response_mapper import map_pipeline_result_to_public


_, _encoded_png = cv2.imencode(".png", np.full((4, 4, 3), 255, dtype=np.uint8))
PNG_BYTES = _encoded_png.tobytes()


def client(raise_server_exceptions=True):
    return TestClient(app, raise_server_exceptions=raise_server_exceptions)


def fake_internal_result(**overrides):
    result = {
        "document_type": "pdf",
        "document_status": "success",
        "classification": "native_text",
        "page_count": 1,
        "failed_page_count": 0,
        "pages": [
            {
                "page_number": 1,
                "status": "success",
                "classification": "native_text",
                "extraction_strategy": "pdf_native_text",
                "row_count": 1,
                "rows": [],
                "page_quality": {"score": 0.95, "grade": "excellent", "review_required": False, "review_priority": 4, "reasons": []},
            }
        ],
        "rows": [
            {
                "row_id": "page-0001-row-0001",
                "page_number": 1,
                "source_type": "pdf_native_text",
                "test_name_raw": "الهيموغلوبين",
                "canonical_name": "Hemoglobin",
                "cells": {"test_name": "Hemoglobin", "result_value": "13.5", "unit": "g/dL", "reference_range": "13.0 - 17.0", "flag": None},
                "validation": {
                    "raw_test_name": "الهيموغلوبين",
                    "canonical_name": "Hemoglobin",
                    "test_code": "CBC_HGB",
                    "result": {"raw": "13.5", "normalized_text": "13.5", "parsed": {"kind": "numeric", "value": 13.5}, "warnings": []},
                    "unit": {"raw": "g/dL", "normalized": "g/dL", "warnings": []},
                    "reference_range": {"raw": "13.0 - 17.0", "normalized_text": "13.0 - 17.0", "parsed": {"kind": "interval"}, "warnings": []},
                    "flag": {"raw": None, "normalized": None, "warnings": []},
                    "field_confidence": {
                        "result_value": {"source": None, "structural": 0.98, "semantic": 1.0, "calibrated": 0.99, "availability": "source_not_applicable"}
                    },
                    "row_quality": {"score": 0.95, "grade": "excellent", "review_required": False, "review_priority": 4, "highest_severity": "info", "reasons": []},
                    "review_status": "accepted",
                    "validation_warnings": [],
                },
            }
        ],
        "document_quality": {"score": 0.95, "grade": "excellent", "review_required": False, "review_priority": 4, "reasons": []},
        "review_queue": [],
        "validation_summary": {},
    }
    result.update(overrides)
    return result


def test_app_imports_successfully():
    assert app.title == "Medical Laboratory OCR API"


def test_openapi_schema_generates_without_ocr_initialization():
    schema = app.openapi()

    assert schema["info"]["title"] == "Medical Laboratory OCR API"


def test_swagger_redoc_and_openapi_routes_exist():
    c = client()

    assert c.get("/docs").status_code == 200
    assert c.get("/redoc").status_code == 200
    assert c.get("/openapi.json").status_code == 200


def test_health_returns_version():
    response = client().get("/health")

    assert response.status_code == 200
    assert response.json()["version"] == "1.0.0"


def test_readiness_returns_dependency_checks():
    data = client().get("/api/v1/health/ready").json()

    assert "checks" in data
    assert "medical_registry" in data["checks"]


def test_info_returns_supported_types_and_contract():
    data = client().get("/api/v1/info").json()

    assert ".pdf" in data["supported_file_extensions"]
    assert "response_contract_version" in data
    assert "does not provide medical diagnosis" in data["medical_disclaimer"]


def test_missing_file_returns_standard_error():
    response = client().post("/api/v1/ocr/analyze", data={"language": "en"})

    assert response.status_code == 422
    assert response.json()["success"] is False
    assert response.json()["error"]["code"] == "invalid_request"


def test_empty_file_rejected():
    response = client().post("/api/v1/ocr/analyze", files={"file": ("empty.png", b"", "image/png")})

    assert response.status_code == 400
    assert response.json()["error"]["code"] == "empty_file"


def test_unsupported_extension_rejected():
    response = client().post("/api/v1/ocr/analyze", files={"file": ("x.exe", b"MZ", "application/octet-stream")})

    assert response.status_code == 415
    assert response.json()["error"]["code"] == "unsupported_file_type"


def test_fake_pdf_signature_rejected():
    response = client().post("/api/v1/ocr/analyze", files={"file": ("x.pdf", b"not a pdf", "application/pdf")})

    assert response.status_code == 415
    assert response.json()["error"]["code"] == "invalid_file_signature"


def test_invalid_image_rejected_safely():
    response = client().post("/api/v1/ocr/analyze", files={"file": ("x.png", b"\x89PNG\r\n\x1a\nbad", "image/png")})

    assert response.status_code == 415
    assert response.json()["error"]["code"] == "invalid_image"


def test_oversized_upload_returns_413():
    app.dependency_overrides[get_settings] = lambda: APISettings(max_upload_bytes=4)
    try:
        response = client().post("/api/v1/ocr/analyze", files={"file": ("x.png", PNG_BYTES, "image/png")})
    finally:
        app.dependency_overrides.clear()

    assert response.status_code == 413
    assert response.json()["error"]["code"] == "file_too_large"


def test_legacy_language_field_is_ignored_for_api004(monkeypatch):
    async def fake_analyze_upload(**kwargs):
        assert kwargs["language"] == "auto"
        return fake_internal_result(document_type="image", input_type="image", classification="image", pages=[])

    monkeypatch.setattr("api.routes.ocr.analyze_upload", fake_analyze_upload)
    response = client().post("/api/v1/ocr/analyze", data={"language": "fr"}, files={"file": ("x.png", PNG_BYTES, "image/png")})

    assert response.status_code == 200
    assert response.json()["response_profile"]["name"] == "report"


def test_invalid_preprocessing_step_rejected():
    response = client().post("/api/v1/ocr/analyze", data={"preprocessing_step": "bad"}, files={"file": ("x.png", PNG_BYTES, "image/png")})

    assert response.status_code == 422
    assert response.json()["error"]["code"] == "invalid_preprocessing_step"


def test_success_envelope_and_request_id(monkeypatch):
    async def fake_analyze_upload(**kwargs):
        return fake_internal_result(document_type="image", input_type="image", classification="image", pages=[])

    monkeypatch.setattr("api.routes.ocr.analyze_upload", fake_analyze_upload)
    response = client().post("/api/v1/ocr/analyze", headers={"X-Request-ID": "ocr-test-1"}, files={"file": ("x.png", PNG_BYTES, "image/png")})
    data = response.json()

    assert response.status_code == 200
    assert response.headers["X-Request-ID"] == "ocr-test-1"
    assert data["success"] is True
    assert data["request_id"] == "ocr-test-1"
    assert data["report"]["tests_count"] >= 0


def test_invalid_request_id_is_replaced(monkeypatch):
    async def fake_analyze_upload(**kwargs):
        return fake_internal_result()

    monkeypatch.setattr("api.routes.ocr.analyze_upload", fake_analyze_upload)
    response = client().post("/api/v1/ocr/analyze", headers={"X-Request-ID": "../bad"}, files={"file": ("x.pdf", b"%PDF-1.4\n%%EOF", "application/pdf")})

    assert response.json()["request_id"].startswith("ocr-")
    assert response.json()["request_id"] != "../bad"


def test_arabic_name_separate_from_canonical_english():
    public = map_pipeline_result_to_public(internal=fake_internal_result(), original_filename="a.pdf", language="ar")
    test = public["tests"][0]

    assert test["original_test_name"] == "الهيموغلوبين"
    assert test["canonical_name"] == "Hemoglobin"


def test_raw_and_normalized_values_remain_separate():
    test = map_pipeline_result_to_public(internal=fake_internal_result(), original_filename="a.pdf", language="en")["tests"][0]

    assert test["value"]["raw"] == "13.5"
    assert test["value"]["normalized"] == "13.5"
    assert test["value"]["parsed"] == 13.5


def test_missing_unit_remains_null():
    result = fake_internal_result()
    result["rows"][0]["validation"]["unit"] = {"raw": None, "normalized": None, "warnings": ["missing_unit"]}
    test = map_pipeline_result_to_public(internal=result, original_filename="a.pdf", language="en")["tests"][0]

    assert test["unit"]["raw"] is None
    assert test["unit"]["normalized"] is None


def test_native_source_confidence_remains_null():
    test = map_pipeline_result_to_public(internal=fake_internal_result(), original_filename="a.pdf", language="en")["tests"][0]

    assert test["confidence"]["result_value"]["source"] is None


def test_critical_review_reason_not_hidden():
    result = fake_internal_result()
    result["review_queue"] = [{"rank": 1, "scope": "row", "priority": 90, "severity": "critical", "reason_codes": ["missing_result"]}]
    public = map_pipeline_result_to_public(internal=result, original_filename="a.pdf", language="en")

    assert public["review_queue"][0]["reason_codes"] == ["missing_result"]


def test_internal_paths_and_tokens_are_omitted_by_default():
    public = map_pipeline_result_to_public(internal={**fake_internal_result(), "ocr_tokens": [{"text": "secret"}], "input_path": "C:/secret/report.pdf"}, original_filename="report.pdf", language="en")
    encoded = json.dumps(public, ensure_ascii=False)

    assert "C:/secret" not in encoded
    assert "ocr_tokens" not in encoded


def test_custom_api_error_uses_one_envelope(monkeypatch):
    async def fail(**kwargs):
        raise APIError("pdf_encrypted", "Encrypted PDF is not supported.")

    monkeypatch.setattr("api.routes.ocr.analyze_upload", fail)
    response = client().post("/api/v1/ocr/analyze", files={"file": ("x.pdf", b"%PDF-1.4\n%%EOF", "application/pdf")})

    assert response.status_code == 400
    assert set(response.json()) == {"success", "request_id", "api_version", "response_contract_version", "report", "error"}


def test_unexpected_error_returns_internal_error(monkeypatch):
    async def fail(**kwargs):
        raise ValueError("secret stack")

    monkeypatch.setattr("api.routes.ocr.analyze_upload", fail)
    response = client(raise_server_exceptions=False).post("/api/v1/ocr/analyze", files={"file": ("x.pdf", b"%PDF-1.4\n%%EOF", "application/pdf")})

    assert response.status_code == 500
    assert response.json()["error"]["code"] == "internal_error"
    assert "Traceback" not in response.text
    assert "secret stack" not in response.text


def test_workspace_is_cleaned_after_success(tmp_path, monkeypatch):
    def fake_engine(language, settings):
        return object()

    def fake_pipeline(settings, ocr=None, debug_sink=None):
        assert Path(settings.image_path).exists()
        return fake_internal_result(document_type="image", input_type="image", classification="image", pages=[])

    monkeypatch.setattr("api.services.ocr_service.get_ocr_engine", fake_engine)
    monkeypatch.setattr("api.services.ocr_service.run_pipeline", fake_pipeline)
    app.dependency_overrides[get_settings] = lambda: APISettings(temp_root=tmp_path)
    try:
        response = client().post("/api/v1/ocr/analyze", files={"file": ("x.png", PNG_BYTES, "image/png")})
    finally:
        app.dependency_overrides.clear()

    assert response.status_code == 200
    assert list(tmp_path.iterdir()) == []


def test_workspace_is_cleaned_after_failure(tmp_path, monkeypatch):
    def fake_engine(language, settings):
        return object()

    def fake_pipeline(settings, ocr=None, debug_sink=None):
        raise RuntimeError("boom")

    monkeypatch.setattr("api.services.ocr_service.get_ocr_engine", fake_engine)
    monkeypatch.setattr("api.services.ocr_service.run_pipeline", fake_pipeline)
    app.dependency_overrides[get_settings] = lambda: APISettings(temp_root=tmp_path)
    try:
        response = client().post("/api/v1/ocr/analyze", files={"file": ("x.png", PNG_BYTES, "image/png")})
    finally:
        app.dependency_overrides.clear()

    assert response.status_code == 500
    assert response.json()["error"]["code"] == "ocr_processing_failed"
    assert list(tmp_path.iterdir()) == []


def test_filename_traversal_is_neutralized(tmp_path, monkeypatch):
    seen = {}

    def fake_engine(language, settings):
        return object()

    def fake_pipeline(settings, ocr=None, debug_sink=None):
        seen["path"] = Path(settings.image_path)
        return fake_internal_result(document_type="image", input_type="image", classification="image", pages=[])

    monkeypatch.setattr("api.services.ocr_service.get_ocr_engine", fake_engine)
    monkeypatch.setattr("api.services.ocr_service.run_pipeline", fake_pipeline)
    app.dependency_overrides[get_settings] = lambda: APISettings(temp_root=tmp_path)
    try:
        response = client().post("/api/v1/ocr/analyze", files={"file": ("../x.png", PNG_BYTES, "image/png")})
    finally:
        app.dependency_overrides.clear()

    assert response.status_code == 200
    assert seen["path"].name == "x.png"


def test_openapi_analyze_endpoint_and_examples_present():
    schema = client().get("/openapi.json").json()
    analyze = schema["paths"]["/api/v1/ocr/analyze"]["post"]
    encoded = json.dumps(analyze)

    assert "multipart/form-data" in encoded
    assert "automatic Arabic/English" in encoded
    assert "medical diagnosis" in encoded
    assert "unsupported_file_type" in encoded


def test_safe_request_id_accepts_valid_and_rejects_pathlike():
    assert safe_request_id("abc-123") == "abc-123"
    assert safe_request_id("../bad").startswith("ocr-")
