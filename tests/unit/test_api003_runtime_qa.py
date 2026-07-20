import asyncio
import json
import os
import sys
from pathlib import Path

ENV311_SITE_PACKAGES = Path.home() / ".conda" / "envs" / "env311" / "Lib" / "site-packages"
if ENV311_SITE_PACKAGES.exists() and str(ENV311_SITE_PACKAGES) not in sys.path:
    sys.path.insert(0, str(ENV311_SITE_PACKAGES))

import cv2
import numpy as np
import pymupdf
import pytest
from fastapi.testclient import TestClient

from api.app import app
from api.config import APISettings, get_api_settings
from api.dependencies import get_settings
from api.errors import APIError
from api.runtime import OCR_CONCURRENCY_GUARD, build_request_log_record, reset_runtime_state_for_tests
from api.services import ocr_service
from ocr.model_provider import reset_model_provider_for_tests
from scripts.check_api_runtime import check_api_runtime
from scripts.export_openapi import render_openapi
from runtime_api_test_pack.run_api_runtime_pack import discover_runtime_cases, summarize_response


_, _encoded_png = cv2.imencode(".png", np.full((8, 8, 3), 255, dtype=np.uint8))
PNG_BYTES = _encoded_png.tobytes()


@pytest.fixture(autouse=True)
def clean_api_state():
    reset_runtime_state_for_tests()
    ocr_service._OCR_ENGINES.clear()
    reset_model_provider_for_tests()
    app.dependency_overrides.clear()
    yield
    reset_runtime_state_for_tests()
    ocr_service._OCR_ENGINES.clear()
    reset_model_provider_for_tests()
    app.dependency_overrides.clear()


def client(raise_server_exceptions=True):
    return TestClient(app, raise_server_exceptions=raise_server_exceptions)


def fake_internal_result(**overrides):
    result = {
        "document_type": "image",
        "input_type": "image",
        "document_status": "success",
        "classification": "image",
        "page_count": 1,
        "pages": [],
        "rows": [],
        "document_quality": {"score": 0.9, "grade": "good", "review_required": False, "review_priority": 10, "reasons": []},
        "review_queue": [],
    }
    result.update(overrides)
    return result


def make_pdf(path: Path, *, page_count: int = 1, width: int = 300, height: int = 300, text: bool = True) -> Path:
    doc = pymupdf.open()
    for index in range(page_count):
        page = doc.new_page(width=width, height=height)
        if text:
            page.insert_text((36, 72), f"Hemoglobin Result Unit Range page {index + 1}\nGlucose 92 mg/dL 70-110\nCreatinine 1.0 mg/dL 0.6-1.2")
    doc.save(str(path))
    doc.close()
    return path


def test_app_imports_openapi_generates_and_no_ocr_initialization():
    schema = app.openapi()

    assert schema["info"]["title"] == "Medical Laboratory OCR API"
    assert ocr_service._OCR_ENGINES == {}


def test_startup_validates_profiles_and_required_routes_exist():
    status, failures = check_api_runtime()
    route_paths = {getattr(route, "path", "") for route in app.routes}

    assert status == "PASS", failures
    assert {"/health", "/api/v1/health/ready", "/api/v1/info", "/api/v1/ocr/analyze", "/api/v1/response-profiles"} <= route_paths


def test_timeout_returns_504_preserves_request_id_and_releases_slot(monkeypatch):
    async def slow_upload(**kwargs):
        await asyncio.sleep(0.05)
        return fake_internal_result()

    monkeypatch.setattr("api.routes.ocr.analyze_upload", slow_upload)
    app.dependency_overrides[get_settings] = lambda: APISettings(request_timeout_seconds=0.001)

    response = client().post("/api/v1/ocr/analyze", headers={"X-Request-ID": "timeout-1"}, files={"file": ("x.png", PNG_BYTES, "image/png")})

    assert response.status_code == 504
    assert response.headers["X-Request-ID"] == "timeout-1"
    assert response.json()["error"]["code"] == "request_timeout"
    assert OCR_CONCURRENCY_GUARD.snapshot()["active"] == 0


def test_concurrency_guard_allows_limit_rejects_excess_and_releases(monkeypatch):
    calls = {"count": 0}

    async def fake_upload(**kwargs):
        calls["count"] += 1
        return fake_internal_result()

    monkeypatch.setattr("api.routes.ocr.analyze_upload", fake_upload)
    app.dependency_overrides[get_settings] = lambda: APISettings(max_concurrent_ocr_requests=1)

    assert asyncio.run(OCR_CONCURRENCY_GUARD.acquire(1)) is True
    busy = client().post("/api/v1/ocr/analyze", files={"file": ("x.png", PNG_BYTES, "image/png")})
    assert busy.status_code == 503
    assert busy.json()["error"]["code"] == "service_busy"
    assert calls["count"] == 0
    assert client().get("/health").status_code == 200
    asyncio.run(OCR_CONCURRENCY_GUARD.release())

    ok = client().post("/api/v1/ocr/analyze", files={"file": ("x.png", PNG_BYTES, "image/png")})
    assert ok.status_code == 200
    assert OCR_CONCURRENCY_GUARD.snapshot()["active"] == 0


def test_concurrency_slot_released_after_failure(monkeypatch):
    async def fail_upload(**kwargs):
        raise APIError("ocr_processing_failed", "OCR processing failed.")

    monkeypatch.setattr("api.routes.ocr.analyze_upload", fail_upload)
    response = client().post("/api/v1/ocr/analyze", files={"file": ("x.png", PNG_BYTES, "image/png")})

    assert response.status_code == 500
    assert OCR_CONCURRENCY_GUARD.snapshot()["active"] == 0


def test_image_pixel_limit_truncated_image_filename_and_null_byte_rejected():
    app.dependency_overrides[get_settings] = lambda: APISettings(max_image_pixels=1)
    too_large = client().post("/api/v1/ocr/analyze", files={"file": ("x.png", PNG_BYTES, "image/png")})
    assert too_large.status_code == 413
    assert too_large.json()["error"]["code"] == "image_pixel_limit_exceeded"
    app.dependency_overrides.clear()

    truncated = client().post("/api/v1/ocr/analyze", files={"file": ("x.png", b"\x89PNG\r\n\x1a\nbad", "image/png")})
    assert truncated.status_code == 415
    assert truncated.json()["error"]["code"] == "invalid_image"

    app.dependency_overrides[get_settings] = lambda: APISettings(max_filename_chars=5)
    long_name = client().post("/api/v1/ocr/analyze", files={"file": ("toolong.png", PNG_BYTES, "image/png")})
    assert long_name.status_code == 413
    assert long_name.json()["error"]["code"] == "filename_too_long"
    app.dependency_overrides.clear()

    class FakeUpload:
        filename = "bad\x00.png"
        content_type = "image/png"

        async def read(self, _size):
            return b""

        async def close(self):
            return None

    with pytest.raises(APIError) as exc:
        asyncio.run(ocr_service.prepare_upload(FakeUpload(), APISettings()))
    assert exc.value.code == "invalid_request"


def test_pdf_page_count_render_limits_malformed_and_native_without_ocr(tmp_path, monkeypatch):
    many_pages = make_pdf(tmp_path / "many.pdf", page_count=2)
    app.dependency_overrides[get_settings] = lambda: APISettings(max_pdf_pages=1)
    page_limit = client().post("/api/v1/ocr/analyze", files={"file": ("many.pdf", many_pages.read_bytes(), "application/pdf")})
    assert page_limit.status_code == 413
    assert page_limit.json()["error"]["code"] == "pdf_page_limit_exceeded"
    app.dependency_overrides.clear()

    huge = make_pdf(tmp_path / "huge.pdf", width=1000, height=1000)
    app.dependency_overrides[get_settings] = lambda: APISettings(pdf_max_rendered_pixels=100)
    render_limit = client().post("/api/v1/ocr/analyze", files={"file": ("huge.pdf", huge.read_bytes(), "application/pdf")})
    assert render_limit.status_code == 413
    assert render_limit.json()["error"]["code"] == "pdf_render_limit_exceeded"
    app.dependency_overrides.clear()

    malformed = client().post("/api/v1/ocr/analyze", files={"file": ("bad.pdf", b"%PDF-not-valid", "application/pdf")})
    assert malformed.status_code in {400, 415}
    assert malformed.json()["error"]["code"] in {"invalid_pdf", "invalid_file_signature"}

    native = make_pdf(tmp_path / "native.pdf")

    async def fake_upload(**kwargs):
        raise AssertionError("route should use service mock below")

    def no_ocr(*args, **kwargs):
        raise AssertionError("PaddleOCR should not initialize for native PDF")

    def fake_pipeline(settings, ocr=None):
        assert ocr is None
        return fake_internal_result(document_type="pdf", input_type="pdf", classification="native_text", pages=[{"page_number": 1, "status": "success", "classification": "native_text"}])

    monkeypatch.setattr("api.services.ocr_service.get_ocr_engine", no_ocr)
    monkeypatch.setattr("api.services.ocr_service.run_pipeline", fake_pipeline)
    monkeypatch.setattr("api.routes.ocr.analyze_upload", ocr_service.analyze_upload)
    native_response = client().post("/api/v1/ocr/analyze", files={"file": ("native.pdf", native.read_bytes(), "application/pdf")})
    assert native_response.status_code == 200


def test_headers_present_and_docs_remain_functional(monkeypatch):
    async def fake_upload(**kwargs):
        return fake_internal_result()

    monkeypatch.setattr("api.routes.ocr.analyze_upload", fake_upload)
    response = client().post("/api/v1/ocr/analyze", headers={"X-Request-ID": "hdr-1"}, files={"file": ("x.png", PNG_BYTES, "image/png")})

    assert response.headers["X-Request-ID"] == "hdr-1"
    assert response.headers["Cache-Control"] == "no-store"
    assert response.headers["X-Content-Type-Options"] == "nosniff"
    assert float(response.headers["X-Processing-Time-Ms"]) >= 0
    assert client().get("/docs").status_code == 200


def test_cors_allowed_disallowed_preflight_and_bad_origin_config(monkeypatch):
    allowed = client().options(
        "/api/v1/ocr/analyze",
        headers={"Origin": "http://localhost:3000", "Access-Control-Request-Method": "POST"},
    )
    disallowed = client().options(
        "/api/v1/ocr/analyze",
        headers={"Origin": "http://evil.example", "Access-Control-Request-Method": "POST"},
    )

    assert allowed.status_code == 200
    assert allowed.headers["access-control-allow-origin"] == "http://localhost:3000"
    assert "access-control-allow-origin" not in disallowed.headers
    exposed = client().get("/health", headers={"Origin": "http://localhost:3000"})
    assert "X-Request-ID" in exposed.headers["access-control-expose-headers"]

    monkeypatch.setenv("API_CORS_ORIGINS", "*,not-a-url")
    with pytest.raises(ValueError):
        get_api_settings()


def test_readiness_reports_dependencies_profiles_and_registry_without_init(monkeypatch):
    monkeypatch.setattr(ocr_service, "_OCR_ENGINES", {})
    data = client().get("/api/v1/health/ready").json()

    assert data["checks"]["pymupdf"]["status"] in {"available", "unavailable"}
    assert data["checks"]["paddleocr"]["status"] in {"available_not_initialized", "unavailable"}
    assert data["checks"]["response_profiles"]["count"] == 4
    assert data["checks"]["medical_registry"]["status"] == "available"


def test_openapi_check_payload_documents_limits_errors_profiles_and_disclaimer(tmp_path):
    current = render_openapi()
    artifact = tmp_path / "openapi.json"
    artifact.write_text(current, encoding="utf-8")
    encoded = json.dumps(json.loads(current))

    assert artifact.read_text(encoding="utf-8") == current
    artifact.write_text("{}", encoding="utf-8")
    assert artifact.read_text(encoding="utf-8") != current
    assert "request_timeout" in encoded
    assert "service_busy" in encoded
    assert "image_pixel_limit_exceeded" in encoded
    assert "pdf_render_limit_exceeded" in encoded
    assert "mixed_arabic_english_report" in encoded
    assert "integration_image" in encoded
    assert "medical diagnosis" in encoded


def test_runtime_pack_helpers_are_deterministic_and_summaries_are_structural():
    cases = discover_runtime_cases(Path("fixtures"))
    summary = summarize_response(
        {"name": "native_english_full", "language": "en", "profile": "full"},
        200,
        {
            "success": True,
            "request_id": "runtime-1",
        "response_profile": {"name": "report"},
        "report": {
            "status": "success",
            "document_type": "pdf",
            "pages_count": 1,
            "tests_count": 1,
            "needs_review": False,
            "tests": [{"id": "row-1"}],
            "review_count": 0,
        },
        },
    )

    assert [case["name"] for case in cases] == ["native_english_report", "native_english_full", "native_english_integration", "scanned_arabic_report", "mixed_multi_page_report", "invalid_signature"]
    assert summary["request_id"] == "runtime-1"
    assert summary["profile"] == "report"
    assert summary["row_count"] == 1
    assert "raw" not in summary


def test_privacy_safe_log_record_contains_metadata_only():
    class State:
        request_id = "log-1"
        upload_size_bytes = 12
        document_type = "pdf"
        selected_profile = "full"
        selected_language = "en"
        page_count = 1
        row_count = 2
        document_status = "success"
        quality_grade = "good"
        review_required = False
        error_code = None

    class Request:
        method = "POST"
        state = State()

        class URL:
            path = "/api/v1/ocr/analyze"

        url = URL()

    class Response:
        status_code = 200

    record = build_request_log_record(Request(), Response(), 12.3)
    encoded = json.dumps(record)

    assert record["request_id"] == "log-1"
    assert "tokens" not in encoded
    assert "patient" not in encoded.lower()
