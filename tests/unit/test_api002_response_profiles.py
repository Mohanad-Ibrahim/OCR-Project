import copy
import json
import sys
from pathlib import Path

ENV311_SITE_PACKAGES = Path.home() / ".conda" / "envs" / "env311" / "Lib" / "site-packages"
if ENV311_SITE_PACKAGES.exists() and str(ENV311_SITE_PACKAGES) not in sys.path:
    sys.path.insert(0, str(ENV311_SITE_PACKAGES))

import pytest
from fastapi.testclient import TestClient

from api.app import app
from api.config import APISettings
from api.dependencies import get_settings
from api.response_mapper import apply_response_profile, map_pipeline_result_to_public
from api.response_profiles import (
    DEFAULT_PROFILE_NAME,
    get_profile,
    list_profile_metadata,
    reload_profiles_for_tests,
    validate_profile,
)


PDF_BYTES = b"%PDF-1.4\n%%EOF"


def client():
    return TestClient(app)


def internal_result(*, page_count=1, status="success", failed_pages=0, with_error=False):
    pages = []
    for index in range(page_count):
        errors = [{"code": "pdf_render_failed", "message": "safe"}] if with_error and index == 0 else []
        pages.append(
            {
                "page_number": index + 1,
                "status": "failed" if errors else "success",
                "classification": "native_text",
                "extraction_strategy": "pdf_native_text",
                "row_count": 1,
                "warnings": [],
                "errors": errors,
                "page_quality": {"score": 0.9, "grade": "good", "review_required": bool(errors), "review_priority": 70 if errors else 5, "reasons": []},
            }
        )
    return {
        "document_type": "pdf",
        "document_status": status,
        "classification": "native_text",
        "page_count": page_count,
        "failed_page_count": failed_pages,
        "pages": pages,
        "rows": [
            {
                "row_id": "page-0001-row-0001",
                "page_number": 1,
                "source_type": "pdf_native_text",
                "test_name_raw": "الهيموغلوبين",
                "canonical_name": "Hemoglobin",
                "validation": {
                    "raw_test_name": "الهيموغلوبين",
                    "canonical_name": "Hemoglobin",
                    "test_code": "CBC_HGB",
                    "kbs_test_id": "hemoglobin",
                    "result": {"raw": "0", "normalized_text": "0", "parsed": {"kind": "numeric", "value": 0.0}, "warnings": []},
                    "unit": {"raw": None, "normalized": None, "warnings": []},
                    "reference_range": {"raw": "13-17", "normalized_text": "13 - 17", "parsed": {"kind": "interval"}, "warnings": []},
                    "flag": {"raw": None, "normalized": None, "warnings": []},
                    "field_confidence": {
                        "result_value": {
                            "source": None,
                            "structural": 0.95,
                            "semantic": 1.0,
                            "calibrated": 0.97,
                            "availability": "source_not_applicable",
                            "reasons": [{"code": "native_pdf_no_ocr_confidence"}],
                        }
                    },
                    "row_quality": {"score": 0.0, "grade": "poor", "review_required": False, "review_priority": 0, "highest_severity": "info", "reasons": []},
                    "review_status": "accepted",
                    "validation_warnings": [],
                    "review_reasons": [],
                },
            }
        ],
        "document_quality": {"score": 0.0, "grade": "poor", "review_required": False, "review_priority": 0, "reasons": []},
        "review_queue": [{"rank": 1, "scope": "row", "priority": 0, "severity": "info", "reason_codes": []}],
        "validation_summary": {"accepted_row_count": 1},
        "text_direction_summary": {"document_direction": "rtl"},
        "pdf_diagnostics": {"parser": "pymupdf"},
    }


def canonical_envelope(**kwargs):
    include_diagnostics = kwargs.pop("include_diagnostics", True)
    data = map_pipeline_result_to_public(
        internal=internal_result(**kwargs),
        original_filename="report.pdf",
        language="ar",
        include_diagnostics=include_diagnostics,
    )
    return {
        "success": True,
        "request_id": "ocr-test",
        "api_version": "1.0.0",
        "response_contract_version": "1.0",
        "response_profile": {"name": "full", "version": "1.0"},
        "data": data,
        "error": None,
    }


def project(profile_name, envelope=None, include_diagnostics=True):
    profile = get_profile(profile_name)
    return apply_response_profile(envelope or canonical_envelope(include_diagnostics=include_diagnostics), profile, include_diagnostics=include_diagnostics)


def invalid_profile(**overrides):
    data = {
        "profile": {"name": "full", "version": "1.0", "description": "x", "response_contract_version": "1.0", "default": True},
        "include": {"document": True, "quality": True, "pages": True, "tests": True, "review_queue": True, "warnings": True, "diagnostics": True},
        "test_fields": ["row_id", "page_number"],
        "page_fields": ["page_number"],
        "field_aliases": {},
        "include_internal_provenance": True,
        "omit_null_fields": False,
        "omit_empty_lists": False,
        "omit_empty_objects": False,
        "flatten_single_page": False,
    }
    data.update(overrides)
    return data


def test_full_compact_and_integration_profiles_load():
    assert get_profile("full").name == "full"
    assert get_profile("compact").name == "compact"
    assert get_profile("integration").name == "integration"


def test_unknown_profile_rejected():
    with pytest.raises(Exception) as exc:
        get_profile("../../custom")

    assert "response_profile_not_found" in getattr(exc.value, "code", "")


def test_invalid_profile_version_rejected():
    data = invalid_profile(profile={"name": "full", "version": "2.0", "response_contract_version": "1.0"})

    with pytest.raises(ValueError):
        validate_profile(data)


def test_unsupported_contract_version_rejected():
    data = invalid_profile(profile={"name": "full", "version": "1.0", "response_contract_version": "3.0"})

    with pytest.raises(ValueError):
        validate_profile(data)


def test_unknown_top_level_and_test_fields_rejected():
    with pytest.raises(ValueError):
        validate_profile(invalid_profile(include={"secrets": True}))
    with pytest.raises(ValueError):
        validate_profile(invalid_profile(test_fields=["row_id", "merge_metadata"]))


def test_duplicate_alias_collision_and_unsafe_alias_rejected():
    with pytest.raises(ValueError):
        validate_profile(invalid_profile(test_fields=["row_id", "page_number"], field_aliases={"row_id": "id", "page_number": "id"}))
    with pytest.raises(ValueError):
        validate_profile(invalid_profile(test_fields=["row_id", "page_number"], field_aliases={"row_id": "page_number"}))
    with pytest.raises(ValueError):
        validate_profile(invalid_profile(test_fields=["row_id"], field_aliases={"row_id": "../bad"}))


def test_profile_cache_is_deterministic():
    first = list_profile_metadata()
    second = reload_profiles_for_tests()

    assert [item["name"] for item in first] == ["report", "full", "compact", "integration"]
    assert list(second) == ["report", "full", "compact", "integration"]


def test_full_profile_preserves_api001_shape_and_default():
    projected = project("full")

    assert DEFAULT_PROFILE_NAME == "report"
    assert set(projected["data"]) >= {"document", "quality", "pages", "tests", "review_queue", "warnings", "diagnostics"}
    assert "unit" in projected["data"]["tests"][0]
    assert projected["data"]["tests"][0]["unit"]["raw"] is None


def test_compact_profile_omits_pages_review_queue_diagnostics_nulls_and_empty_lists():
    projected = project("compact")
    data = projected["data"]

    assert "tests" in data
    assert "pages" not in data
    assert "review_queue" not in data
    assert "diagnostics" not in data
    assert "flag" not in data["tests"][0]
    assert "warnings" not in data["tests"][0]
    assert data["tests"][0]["page_number"] == 1


def test_full_profile_exposes_kbs_test_id_for_downstream_hint_forwarding():
    # Laravel's OcrResultMapper reads this field to populate ocr_kbs_test_id, which
    # later becomes the analyte_id_hint forwarded to KBS -- if it were silently
    # dropped here, that whole contract would have nothing to carry forward.
    test = project("full")["data"]["tests"][0]

    assert test["test_code"] == "CBC_HGB"
    assert test["kbs_test_id"] == "hemoglobin"


def test_compact_profile_does_not_expose_kbs_test_id():
    test = project("compact")["data"]["tests"][0]

    assert "kbs_test_id" not in test


def test_integration_aliases_and_included_fields():
    test = project("integration")["data"]["tests"][0]

    assert test["id"] == "page-0001-row-0001"
    assert test["page"] == 1
    assert test["original_name"] == "الهيموغلوبين"
    assert test["test_name"] == "Hemoglobin"
    assert "normal_range" in test
    assert "canonical_name" not in test
    assert "quality" not in test
    assert test["kbs_test_id"] == "hemoglobin"


def test_integration_excludes_diagnostics_and_preserves_arabic_and_values():
    data = project("integration")["data"]
    test = data["tests"][0]

    assert "diagnostics" not in data
    assert test["original_name"] == "الهيموغلوبين"
    assert test["value"]["raw"] == "0"
    assert test["value"]["normalized"] == "0"
    assert test["value"]["parsed"] == 0.0
    assert test["review_status"] == "accepted"


def test_projection_does_not_mutate_canonical_or_internal():
    internal = internal_result()
    internal_before = copy.deepcopy(internal)
    canonical = canonical_envelope()
    canonical_before = copy.deepcopy(canonical)

    apply_response_profile(canonical, get_profile("integration"), include_diagnostics=True)

    assert canonical == canonical_before
    assert internal == internal_before


def test_false_and_numeric_zero_are_not_removed_and_required_envelope_fields_remain():
    projected = project("integration")
    test = projected["data"]["tests"][0]

    assert projected["success"] is True
    assert set(projected) >= {"success", "request_id", "api_version", "response_contract_version", "data", "error"}
    assert projected["data"]["quality"]["review_required"] is False
    assert test["value"]["parsed"] == 0.0


def test_multi_page_pdf_is_not_flattened_when_pages_included():
    profile_data = invalid_profile(
        profile={"name": "full", "version": "1.0", "response_contract_version": "1.0"},
        flatten_single_page=True,
    )
    profile = validate_profile(profile_data)
    projected = apply_response_profile(canonical_envelope(page_count=2), profile, include_diagnostics=True)

    assert "pages" in projected["data"]
    assert len(projected["data"]["pages"]) == 2


def test_partial_single_page_is_not_flattened_unsafely_and_page_errors_visible():
    envelope = canonical_envelope(status="partial", failed_pages=1, with_error=True)
    projected = apply_response_profile(envelope, get_profile("full"), include_diagnostics=True)

    assert "pages" in projected["data"]
    assert projected["data"]["pages"][0]["error"]["code"] == "pdf_render_failed"
    assert projected["data"]["pages"][0]["errors"][0]["code"] == "pdf_render_failed"


def test_diagnostics_require_request_and_profile_permission():
    assert "diagnostics" not in project("full", include_diagnostics=False)["data"]
    assert "diagnostics" in project("full", include_diagnostics=True)["data"]
    assert "diagnostics" not in project("compact", include_diagnostics=True)["data"]


def test_response_profile_form_field_accepted_with_default_report(monkeypatch):
    async def fake_analyze_upload(**kwargs):
        return internal_result()

    monkeypatch.setattr("api.routes.ocr.analyze_upload", fake_analyze_upload)
    response = client().post("/api/v1/ocr/analyze", files={"file": ("x.pdf", PDF_BYTES, "application/pdf")})

    assert response.status_code == 200
    assert response.json()["response_profile"]["name"] == "report"
    assert "tests" in response.json()["report"]


def test_compact_profile_returns_compact_response(monkeypatch):
    async def fake_analyze_upload(**kwargs):
        return internal_result()

    monkeypatch.setattr("api.routes.ocr.analyze_upload", fake_analyze_upload)
    response = client().post("/api/v1/ocr/analyze", data={"response_profile": "compact"}, files={"file": ("x.pdf", PDF_BYTES, "application/pdf")})

    assert response.status_code == 200
    assert response.json()["response_profile"]["name"] == "compact"
    assert "report" in response.json()
    assert "data" not in response.json()


def test_integration_profile_returns_aliases(monkeypatch):
    async def fake_analyze_upload(**kwargs):
        return internal_result()

    monkeypatch.setattr("api.routes.ocr.analyze_upload", fake_analyze_upload)
    response = client().post("/api/v1/ocr/analyze", data={"response_profile": "integration"}, files={"file": ("x.pdf", PDF_BYTES, "application/pdf")})
    test = response.json()["report"]["tests"][0]

    assert response.status_code == 200
    assert "original_name" in test
    assert "name" in test


def test_unknown_profile_returns_standardized_error(monkeypatch):
    async def fake_analyze_upload(**kwargs):
        raise AssertionError("service should not be called")

    monkeypatch.setattr("api.routes.ocr.analyze_upload", fake_analyze_upload)
    response = client().post("/api/v1/ocr/analyze", data={"response_profile": "unknown"}, files={"file": ("x.pdf", PDF_BYTES, "application/pdf")})

    assert response.status_code == 400
    assert response.json()["error"]["code"] == "response_profile_not_found"
    assert response.json()["error"]["details"]["profile"] == "unknown"


def test_profile_endpoints_work_and_expose_no_paths():
    list_response = client().get("/api/v1/response-profiles")
    detail_response = client().get("/api/v1/response-profiles/integration")
    encoded = json.dumps(detail_response.json())

    assert list_response.status_code == 200
    assert [item["name"] for item in list_response.json()["profiles"]] == ["report", "full", "compact", "integration"]
    assert detail_response.status_code == 200
    assert "api_response_profiles" not in encoded
    assert "C:" not in encoded


def test_readiness_includes_profile_status():
    checks = client().get("/api/v1/health/ready").json()["checks"]

    assert checks["response_profiles"]["status"] == "ok"
    assert checks["response_profiles"]["count"] == 4


def test_openapi_documents_profiles_and_profile_endpoints():
    schema = client().get("/openapi.json").json()
    encoded = json.dumps(schema)
    examples = schema["paths"]["/api/v1/ocr/analyze"]["post"]["responses"]["200"]["content"]["application/json"]["examples"]

    assert "response_profile" in encoded
    assert "report, full, compact, or integration" in encoded
    assert {"english_image", "arabic_image", "mixed_arabic_english_report", "integration_image"} <= set(examples)
    assert "/api/v1/response-profiles" in schema["paths"]
    assert "/api/v1/response-profiles/{profile_name}" in schema["paths"]
    assert "response_profile_not_found" in encoded
