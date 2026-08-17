import asyncio
import json
import io
import sys
import threading
from pathlib import Path

ENV311_SITE_PACKAGES = Path.home() / ".conda" / "envs" / "env311" / "Lib" / "site-packages"
if ENV311_SITE_PACKAGES.exists() and str(ENV311_SITE_PACKAGES) not in sys.path:
    sys.path.insert(0, str(ENV311_SITE_PACKAGES))

import pytest
from fastapi import UploadFile
from fastapi.testclient import TestClient

import ocr.model_provider as model_provider
from api.app import app
from api.config import APISettings
from api.report_mapper import map_pipeline_result_to_report
from api.response_profiles import DEFAULT_PROFILE_NAME, get_profile
from api.services import ocr_service
from ocr.model_provider import MODEL_PROVIDER, reset_model_provider_for_tests


PDF_BYTES = b"%PDF-1.4\n%%EOF"
AR_HGB = "\u0627\u0644\u0647\u064a\u0645\u0648\u063a\u0644\u0648\u0628\u064a\u0646"
AR_GLUCOSE = "\u0633\u0643\u0631 \u0627\u0644\u062f\u0645 \u0627\u0644\u0635\u0627\u0626\u0645"


@pytest.fixture(autouse=True)
def clean_provider():
    reset_model_provider_for_tests()
    yield
    reset_model_provider_for_tests()


def client():
    return TestClient(app)


def row(
    *,
    row_id="page-0001-row-0001",
    page=1,
    name="Hemoglobin",
    original="Hemoglobin",
    code="CBC_HGB",
    value_raw="13.5",
    parsed=None,
    unit="g/dL",
    range_raw="13.0 - 17.0",
    range_parsed=None,
    review_status="accepted",
    warnings=None,
):
    parsed = parsed if parsed is not None else {"kind": "numeric", "value": 13.5}
    range_parsed = range_parsed if range_parsed is not None else {"kind": "interval", "low": 13.0, "high": 17.0}
    warnings = warnings or []
    return {
        "row_id": row_id,
        "page_number": page,
        "source_type": "ocr_image",
        "test_name_raw": original,
        "canonical_name": name,
        "merge_metadata": {"row_y": int(row_id.rsplit("-", 1)[-1])},
        "validation": {
            "raw_test_name": original,
            "canonical_name": name,
            "test_code": code,
            "result": {"raw": value_raw, "normalized_text": value_raw, "parsed": parsed, "warnings": []},
            "unit": {"raw": unit, "normalized": unit, "warnings": []},
            "reference_range": {"raw": range_raw, "normalized_text": range_raw, "parsed": range_parsed, "warnings": []},
            "flag": {"raw": None, "normalized": None, "warnings": []},
            "field_confidence": {},
            "row_quality": {"score": 0.95, "grade": "excellent", "review_required": review_status != "accepted", "review_priority": 4, "reasons": []},
            "review_status": review_status,
            "validation_warnings": warnings,
            "review_reasons": warnings,
        },
    }


def internal_result(rows=None, **overrides):
    result = {
        "document_type": "image",
        "input_type": "image",
        "document_status": "success",
        "classification": "image",
        "page_count": 1,
        "pages": [],
        "rows": rows if rows is not None else [row()],
        "document_quality": {"score": 0.95, "grade": "excellent", "review_required": False, "review_priority": 4, "reasons": []},
        "review_queue": [],
        "validation_summary": {},
        "input_path": "C:/secret/report.png",
        "ocr_tokens": [{"text": "secret"}],
    }
    result.update(overrides)
    return result


def test_analyze_endpoint_has_no_required_language_field_and_openapi_omits_it():
    schema = client().get("/openapi.json").json()
    analyze = schema["paths"]["/api/v1/ocr/analyze"]["post"]
    encoded = json.dumps(analyze)

    assert "automatic Arabic/English" in encoded
    assert '"language"' not in encoded
    assert DEFAULT_PROFILE_NAME == "report"


def test_english_arabic_and_mixed_mocked_ocr_work_without_language(monkeypatch):
    async def fake_upload(**kwargs):
        assert kwargs["language"] == "auto"
        return internal_result(
            rows=[
                row(row_id="page-0001-row-0001", name="Hemoglobin", original="Hemoglobin", unit="g/dL"),
                row(row_id="page-0001-row-0002", name="Fasting Blood Sugar", original=AR_GLUCOSE, code="DIAB_FBS", value_raw="92", parsed={"kind": "numeric", "value": 92.0}, unit="mg/dL"),
                row(row_id="page-0001-row-0003", name="Hemoglobin", original=AR_HGB, unit="g/dL"),
            ]
        )

    monkeypatch.setattr("api.routes.ocr.analyze_upload", fake_upload)
    response = client().post("/api/v1/ocr/analyze", files={"file": ("x.png", b"\x89PNG\r\n\x1a\nfake", "image/png")})
    payload = response.json()

    assert response.status_code == 200
    assert "report" in payload
    assert "data" not in payload
    assert payload["report"]["tests_count"] == 3
    assert payload["report"]["tests"][1]["original_name"] == AR_GLUCOSE
    assert payload["report"]["tests"][1]["unit"] == "mg/dL"
    assert payload["report"]["tests"][2]["original_name"] == AR_HGB


def test_model_provider_lazy_cached_reused_and_concurrent(monkeypatch):
    calls = []

    def fake_create(settings):
        calls.append(settings.paddle_lang)
        return {"lang": settings.paddle_lang}

    monkeypatch.setattr(model_provider, "create_paddle_engine", fake_create)
    from config.settings import AppSettings

    assert MODEL_PROVIDER.diagnostics()["cached_models"] == []
    first = MODEL_PROVIDER.get(AppSettings(), language="auto")
    second = MODEL_PROVIDER.get(AppSettings(), language="auto")
    assert first is second
    assert calls == ["ar"]

    results = []
    threads = [threading.Thread(target=lambda: results.append(MODEL_PROVIDER.get(AppSettings(), language="en"))) for _ in range(5)]
    for item in threads:
        item.start()
    for item in threads:
        item.join()

    assert len({id(item) for item in results}) == 1
    assert calls.count("en") == 1


def test_health_readiness_and_openapi_do_not_initialize_models():
    assert MODEL_PROVIDER.diagnostics()["cached_models"] == []
    assert client().get("/health").status_code == 200
    assert client().get("/api/v1/health/ready").status_code == 200
    assert client().get("/openapi.json").status_code == 200
    assert MODEL_PROVIDER.diagnostics()["cached_models"] == []


def test_native_pdf_path_does_not_initialize_ocr_and_runs_pipeline_once(monkeypatch):
    calls = {"pipeline": 0}

    monkeypatch.setattr(ocr_service, "page_infos_for_pdf", lambda path, settings: [{"page_number": 1, "classification": "native_text"}])

    def fail_if_ocr_requested(language, app_settings):
        raise AssertionError("native-text PDF must not initialize OCR")

    def fake_pipeline(settings, ocr=None, debug_sink=None):
        calls["pipeline"] += 1
        assert ocr is None
        return internal_result(document_type="pdf", input_type="pdf")

    monkeypatch.setattr(ocr_service, "get_ocr_engine", fail_if_ocr_requested)
    monkeypatch.setattr(ocr_service, "run_pipeline", fake_pipeline)

    upload = UploadFile(filename="native.pdf", file=io.BytesIO(PDF_BYTES))
    result = asyncio.run(
        ocr_service.analyze_upload(
            file=upload,
            language="auto",
            preprocessing_step="enhanced",
            continue_on_page_error=True,
            include_diagnostics=False,
            request_id="ocr-api004-native",
            settings=APISettings(),
        )
    )

    assert calls["pipeline"] == 1
    assert result["document_type"] == "pdf"
    assert MODEL_PROVIDER.diagnostics()["cached_models"] == []


def test_default_report_contract_has_ordered_test_objects_and_no_internals(monkeypatch):
    rows = [
        row(row_id="page-0002-row-0002", page=2, name="Creatinine", original="Creatinine", code="RENAL_CREATININE"),
        row(row_id="page-0001-row-0002", page=1, name="Glucose", original="Glucose", code="DIAB_FBS", value_raw="0", parsed={"kind": "numeric", "value": 0.0}, unit="mg/dL"),
        row(row_id="page-0001-row-0001", page=1, name="Hemoglobin", original=AR_HGB),
        {**row(row_id="page-0001-row-0003"), "validation": {"review_status": "rejected"}},
    ]

    async def fake_upload(**kwargs):
        return internal_result(rows=rows)

    monkeypatch.setattr("api.routes.ocr.analyze_upload", fake_upload)
    payload = client().post("/api/v1/ocr/analyze", files={"file": ("x.png", b"\x89PNG\r\n\x1a\nfake", "image/png")}).json()
    encoded = json.dumps(payload, ensure_ascii=False)
    tests = payload["report"]["tests"]

    assert [test["row_id"] for test in tests] == ["page-0001-row-0001", "page-0001-row-0002", "page-0002-row-0002"]
    assert tests[1]["value"] == 0.0
    assert "ocr_tokens" not in encoded
    assert "bbox" not in encoded
    assert "merge_metadata" not in encoded
    assert "C:/secret" not in encoded


def test_value_and_reference_range_mapping_variants():
    rows = [
        row(row_id="page-0001-row-0001", value_raw="Positive", parsed={"kind": "text", "value": "Positive"}, range_raw="<140", range_parsed={"kind": "one_sided", "value": 140.0, "comparator": "<"}),
        row(row_id="page-0001-row-0002", value_raw=None, parsed={}, range_raw=">60", range_parsed={"kind": "one_sided", "value": 60.0, "comparator": ">"}),
        row(row_id="page-0001-row-0003", value_raw="SRNN", parsed={}, range_raw="See note", range_parsed={}, review_status="needs_review", warnings=["unparseable_result"]),
    ]
    report = map_pipeline_result_to_report(internal=internal_result(rows=rows), original_filename="x.png")

    assert report["tests"][0]["value"] == "Positive"
    assert report["tests"][0]["reference_range"] == {"raw": "<140", "min": None, "max": 140.0, "operator": "<"}
    assert report["tests"][1]["value"] is None
    assert report["tests"][1]["reference_range"] == {"raw": ">60", "min": 60.0, "max": None, "operator": ">"}
    assert report["tests"][2]["reference_range"] == {"raw": "See note", "min": None, "max": None, "operator": None}
    assert report["tests"][2]["needs_review"] is True
    assert report["review_count"] == 1


def test_error_envelope_uses_report_null(monkeypatch):
    async def fail(**kwargs):
        raise RuntimeError("boom")

    monkeypatch.setattr("api.routes.ocr.analyze_upload", fail)
    response = TestClient(app, raise_server_exceptions=False).post("/api/v1/ocr/analyze", files={"file": ("x.pdf", PDF_BYTES, "application/pdf")})
    payload = response.json()

    assert response.status_code == 500
    assert set(payload) == {"success", "request_id", "api_version", "response_contract_version", "report", "error"}
    assert payload["response_contract_version"] == "2.0"


def test_full_profile_remains_available_explicitly(monkeypatch):
    async def fake_upload(**kwargs):
        return internal_result()

    monkeypatch.setattr("api.routes.ocr.analyze_upload", fake_upload)
    payload = client().post("/api/v1/ocr/analyze", data={"response_profile": "full"}, files={"file": ("x.pdf", PDF_BYTES, "application/pdf")}).json()

    assert payload["response_profile"]["name"] == "full"
    assert "data" in payload
    assert "pages" in payload["data"]
    assert get_profile("full").name == "full"


def test_integration_profile_uses_minimal_report(monkeypatch):
    async def fake_upload(**kwargs):
        return internal_result()

    monkeypatch.setattr("api.routes.ocr.analyze_upload", fake_upload)
    payload = client().post("/api/v1/ocr/analyze", data={"response_profile": "integration"}, files={"file": ("x.pdf", PDF_BYTES, "application/pdf")}).json()

    assert payload["response_profile"]["name"] == "integration"
    assert "report" in payload
    assert "data" not in payload

    summary = client().get("/api/v1/response-profiles/integration").json()
    assert summary["response_shape"] == "ordered_report"
    assert summary["top_level_field"] == "report"
    assert "normal_range" not in json.dumps(summary)


def test_openapi_documents_report_examples_reference_ranges_and_disclaimer():
    schema = client().get("/openapi.json").json()
    encoded = json.dumps(schema)

    assert "mixed_arabic_english_report" in encoded
    assert "reference_range" in encoded
    assert "value_raw" in encoded
    assert "medical diagnosis" in encoded
    assert "response_profile" in encoded
